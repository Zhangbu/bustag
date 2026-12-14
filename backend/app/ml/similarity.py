"""Item-to-item similarity.

The active model's fitted feature transformer is reused when available so the
similarity space matches the recommender. Without a model, a temporary TF-IDF
vectoriser over namespaced tags and the series prefix provides a graceful
fallback.
"""

from __future__ import annotations

import asyncio
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.ml.features import (
    TAG_SEPARATOR,
    ItemFeatureRecord,
    _tag_analyzer,
    records_to_matrix,
)
from app.ml.predictor import load_active_model_version, load_pipeline
from app.models import Item
from app.services.presenters import load_item_tags

logger = get_logger("ml.similarity")


async def _load_candidates(
    session: AsyncSession,
) -> tuple[list[Item], list[ItemFeatureRecord]]:
    items = list((await session.scalars(select(Item).order_by(Item.id.asc()))).all())
    if not items:
        return [], []

    tag_rows = await load_item_tags(session, [item.id for item in items])
    records = [
        ItemFeatureRecord(
            item_id=item.id,
            fanhao=item.fanhao,
            tags=sorted(
                f"{tag.type_}:{tag.value}" for tag in tag_rows.get(item.id, [])
            ),
            series_prefix=item.series_prefix,
            length_minutes=item.length_minutes,
            release_year=(
                item.release_date.year if item.release_date is not None else None
            ),
        )
        for item in items
    ]
    return items, records


def _fallback_encode(records: list[ItemFeatureRecord]) -> Any | None:
    from sklearn.feature_extraction.text import TfidfVectorizer

    documents: list[str] = []
    for record in records:
        parts = record.tags or []
        if record.series_prefix:
            parts = [*parts, f"series:{record.series_prefix}"]
        documents.append(TAG_SEPARATOR.join(parts))

    if not any(documents):
        return None  # no tag/series vocabulary: nothing can be compared

    vectorizer = TfidfVectorizer(
        analyzer=_tag_analyzer,
        token_pattern=None,
        lowercase=False,
    )
    return vectorizer.fit_transform(documents)


def _encode_with_model(version: Any, records: list[ItemFeatureRecord]) -> Any:
    pipeline = load_pipeline(version)
    transformer = pipeline.named_steps["features"]
    return transformer.transform(records_to_matrix(records))


async def find_similar_items(
    session: AsyncSession,
    item_id: int,
    limit: int = 8,
) -> list[tuple[Item, float]]:
    """Return up to *limit* items most similar to *item_id*.

    Scores are cosine similarities in ``[0.0, 1.0]`` rounded to four decimal
    places, ordered from most to least similar. The target item is excluded.
    """
    limit = max(0, int(limit))
    if limit == 0:
        return []

    items, records = await _load_candidates(session)
    if len(records) < 2:
        return []

    index_by_id = {item.id: index for index, item in enumerate(items)}
    target_index = index_by_id.get(item_id)
    if target_index is None:
        return []

    encoded: Any = None
    version = await load_active_model_version(session)
    if version is not None:
        try:
            encoded = await asyncio.to_thread(_encode_with_model, version, records)
        except Exception:  # noqa: BLE001 - fall back to TF-IDF for bad artifacts
            logger.warning(
                "Could not use active model for similarity; using TF-IDF fallback",
                exc_info=True,
            )
            encoded = None

    if encoded is None:
        encoded = await asyncio.to_thread(_fallback_encode, records)
    if encoded is None:
        return []

    from sklearn.metrics.pairwise import cosine_similarity

    # Slicing keeps a 2D row for both sparse (TF-IDF) and dense (model)
    # encodings; ``encoded[i]`` would collapse a dense matrix to 1D.
    scores = await asyncio.to_thread(
        cosine_similarity,
        encoded[target_index : target_index + 1],
        encoded,
    )
    row = np.asarray(scores).ravel()

    ranked: list[tuple[Item, float]] = []
    for index, raw_score in enumerate(row):
        if index == target_index:
            continue
        similarity = round(min(1.0, max(0.0, float(raw_score))), 4)
        if similarity <= 0.0:
            continue
        ranked.append((items[index], similarity))

    ranked.sort(key=lambda pair: (-pair[1], pair[0].id))
    return ranked[:limit]


__all__ = ["find_similar_items"]
