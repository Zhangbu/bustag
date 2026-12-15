"""Lightweight local cover-image visual feature extraction.

The extractor is CPU-only and has no heavy model dependencies: it combines a
normalised HSV colour histogram, spatial colour moments, gradient direction
statistics (HOG-lite) and global brightness/contrast/saturation descriptors
into one fixed-length L2-normalised vector (83 dimensions).

An external embedding endpoint can be plugged in later via the
``ai.embedding_endpoint`` setting; the local extractor remains the default.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.crawler.image_cache import CoverCache
from app.models import Item, ItemEmbedding
from app.models.base import utcnow

logger = get_logger("ml.vision")

PROVIDER_LOCAL = "local_hsv_hog"
MODALITY_VISUAL = "visual"
IMAGE_SIZE = 64

# Feature block sizes (total 83 dims, inside the 64~96 target range).
_HSV_BINS = (16, 8, 8)  # 32
_SPATIAL_CELLS = 4  # 2x2 grid -> 4 cells * 6 (mean/std RGB) = 24
_ORIENTATION_BINS = 8
_DIFF_BINS = 16  # 8 horizontal + 8 vertical
_GLOBAL_STATS = 3  # brightness, contrast, saturation
VISUAL_VECTOR_DIM = sum(_HSV_BINS) + _SPATIAL_CELLS * 6 + _ORIENTATION_BINS + _DIFF_BINS + _GLOBAL_STATS


def _histogram(values: np.ndarray, bins: int, low: float, high: float) -> np.ndarray:
    counts, _ = np.histogram(values, bins=bins, range=(low, high))
    total = float(values.size) or 1.0
    return counts.astype(np.float32) / total


def _extract_vector_sync(image_path: Path) -> list[float]:
    """Extract the fixed-length visual descriptor from an image file."""
    with Image.open(image_path) as opened:
        transposed = ImageOps.exif_transpose(opened)
        rgb_image = transposed.convert("RGB").resize(
            (IMAGE_SIZE, IMAGE_SIZE), Image.Resampling.LANCZOS
        )
        hsv_image = rgb_image.convert("HSV")

    rgb = np.asarray(rgb_image, dtype=np.float32) / 255.0
    hsv = np.asarray(hsv_image, dtype=np.float32) / 255.0

    # 1. Normalised HSV colour histograms (H=16, S=8, V=8).
    hue_hist = _histogram(hsv[..., 0], _HSV_BINS[0], 0.0, 1.0)
    sat_hist = _histogram(hsv[..., 1], _HSV_BINS[1], 0.0, 1.0)
    val_hist = _histogram(hsv[..., 2], _HSV_BINS[2], 0.0, 1.0)

    # 2. Spatial 2x2 colour moments: mean and standard deviation per channel.
    half = IMAGE_SIZE // 2
    spatial_parts: list[np.ndarray] = []
    for row_slice in (slice(0, half), slice(half, IMAGE_SIZE)):
        for col_slice in (slice(0, half), slice(half, IMAGE_SIZE)):
            cell = rgb[row_slice, col_slice].reshape(-1, 3)
            spatial_parts.append(cell.mean(axis=0))
            spatial_parts.append(cell.std(axis=0))
    spatial = np.concatenate(spatial_parts).astype(np.float32)

    # 3. Gradient descriptors (HOG-lite): signed orientation histogram plus
    # separate horizontal/vertical differential magnitude histograms.
    gray = (
        rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
    ).astype(np.float32)
    gx = np.zeros_like(gray)
    gy = np.zeros_like(gray)
    gx[:, 1:-1] = gray[:, 2:] - gray[:, :-2]
    gy[1:-1, :] = gray[2:, :] - gray[:-2, :]
    magnitude = np.hypot(gx, gy)

    # Orientation in [0, 2*pi) mapped into 8 bins, weighted by magnitude.
    angles = (np.arctan2(gy, gx) + np.pi) / (2.0 * np.pi)
    angle_bins = np.minimum(_ORIENTATION_BINS - 1, (angles * _ORIENTATION_BINS).astype(np.int32))
    orientation = np.bincount(
        angle_bins.ravel(),
        weights=magnitude.ravel(),
        minlength=_ORIENTATION_BINS,
    ).astype(np.float32)
    orientation /= float(magnitude.size) or 1.0

    horizontal = _histogram(np.abs(gx), 8, 0.0, 1.0)
    vertical = _histogram(np.abs(gy), 8, 0.0, 1.0)

    # 4. Global brightness / contrast / saturation statistics.
    brightness = float(np.mean(hsv[..., 2]))
    contrast = float(np.std(hsv[..., 2]))
    saturation = float(np.mean(hsv[..., 1]))
    global_stats = np.array([brightness, contrast, saturation], dtype=np.float32)

    vector = np.concatenate(
        [
            hue_hist,
            sat_hist,
            val_hist,
            spatial,
            orientation,
            horizontal,
            vertical,
            global_stats,
        ]
    ).astype(np.float32)

    norm = float(np.linalg.norm(vector))
    if norm > 1e-12:
        vector = vector / norm
    return [float(round(value, 6)) for value in vector]


def extract_visual_vector(image_path: Path) -> list[float]:
    """Return the L2-normalised visual feature vector for *image_path*."""
    return _extract_vector_sync(Path(image_path))


def _normalize_vector(values: list[float]) -> list[float]:
    vector = np.asarray(values, dtype=np.float32)
    norm = float(np.linalg.norm(vector))
    if norm > 1e-12:
        vector = vector / norm
    return [float(round(value, 6)) for value in vector]


async def _report_progress(progress: Any, current: int, total: int, message: str) -> None:
    if progress is None:
        return
    update = getattr(progress, "update", None)
    if update is not None:
        result = update(progress=current, total=total, message=message)
        if asyncio.iscoroutine(result):
            await result
        return
    if callable(progress):
        result = progress(current, total)
        if asyncio.iscoroutine(result):
            await result


async def index_visual_embeddings(
    session: AsyncSession,
    cover_cache_dir: Path | str | None,
    progress: Any | None = None,
) -> dict[str, Any]:
    """Extract and persist visual vectors for items with cached covers.

    Items without a cached cover are skipped. Existing vectors for an item are
    updated in place, keeping ``UNIQUE(item_id, modality)`` intact.
    """
    cache = CoverCache(Path(cover_cache_dir) if cover_cache_dir is not None else None)
    items = list((await session.scalars(select(Item).order_by(Item.id.asc()))).all())

    existing = {
        row.item_id: row
        for row in (
            await session.scalars(
                select(ItemEmbedding).where(
                    ItemEmbedding.modality == MODALITY_VISUAL
                )
            )
        ).all()
    }

    indexed = 0
    updated = 0
    skipped = 0
    failed = 0
    total = len(items)
    await _report_progress(progress, 0, total, f"Indexing {total} cover images")

    for index, item in enumerate(items, start=1):
        path = cache.path_for(item.fanhao)
        if path is None or not path.is_file():
            skipped += 1
            await _report_progress(
                progress, index, total, f"{item.fanhao}: cover not cached"
            )
            continue

        try:
            vector = await asyncio.to_thread(extract_visual_vector, path)
        except Exception:  # noqa: BLE001 - one corrupt image must not abort the job
            failed += 1
            logger.warning("Failed to extract visual vector for %s", item.fanhao, exc_info=True)
            await _report_progress(progress, index, total, f"{item.fanhao}: extraction failed")
            continue

        vector = _normalize_vector(vector)
        payload = json.dumps(vector)
        now = utcnow()
        row = existing.get(item.id)
        if row is None:
            row = ItemEmbedding(
                item_id=item.id,
                modality=MODALITY_VISUAL,
                provider=PROVIDER_LOCAL,
                dim=len(vector),
                vector_json=payload,
                updated_at=now,
            )
            session.add(row)
            existing[item.id] = row
            indexed += 1
        else:
            row.provider = PROVIDER_LOCAL
            row.dim = len(vector)
            row.vector_json = payload
            row.updated_at = now
            updated += 1

        if index % 20 == 0:
            await session.commit()
        await _report_progress(progress, index, total, f"{item.fanhao}: indexed")

    await session.commit()
    return {
        "total": total,
        "indexed": indexed,
        "updated": updated,
        "processed": indexed + updated,
        "skipped": skipped,
        "missing": skipped,
        "failed": failed,
        "dim": VISUAL_VECTOR_DIM,
        "provider": PROVIDER_LOCAL,
    }


# Backwards/plan-friendly alias for callers that refer to embeddings by name.
extract_visual_embeddings = extract_visual_vector


__all__ = [
    "MODALITY_VISUAL",
    "PROVIDER_LOCAL",
    "VISUAL_VECTOR_DIM",
    "extract_visual_embeddings",
    "extract_visual_vector",
    "index_visual_embeddings",
]
