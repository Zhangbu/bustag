"""Item-to-item similarity.

Supports three modes:

* ``tags``   - tag/series metadata cosine similarity (model transformer or
  TF-IDF fallback), preserving the v1.0 behaviour;
* ``visual`` - cosine similarity over cached cover visual embeddings stored in
  ``item_embeddings(modality='visual')``;
* ``hybrid`` - weighted blend of tag similarity (0.65) and visual similarity
  (0.35), smoothly falling back to tags when a visual vector is missing.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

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
from app.ml.vision import MODALITY_VISUAL
from app.models import Item, ItemEmbedding
from app.services.presenters import load_item_tags

logger = get_logger("ml.similarity")

SimilarityMode = Literal["tags", "visual", "hybrid"]
TAG_WEIGHT = 0.65
VISUAL_WEIGHT = 0.35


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


async def _tag_similarities(
    session: AsyncSession,
    items: list[Item],
    records: list[ItemFeatureRecord],
    target_index: int,
) -> dict[int, float]:
    """Cosine similarity over the tag/model feature space keyed by item id."""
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
        return {}

    from sklearn.metrics.pairwise import cosine_similarity

    # Slicing keeps a 2D row for both sparse (TF-IDF) and dense (model)
    # encodings; ``encoded[i]`` would collapse a dense matrix to 1D.
    scores = await asyncio.to_thread(
        cosine_similarity,
        encoded[target_index : target_index + 1],
        encoded,
    )
    row = np.asarray(scores).ravel()
    result: dict[int, float] = {}
    for index, raw_score in enumerate(row):
        if index == target_index:
            continue
        similarity = round(min(1.0, max(0.0, float(raw_score))), 4)
        if similarity > 0.0:
            result[items[index].id] = similarity
    return result


async def _load_visual_vectors(
    session: AsyncSession,
    item_ids: list[int],
) -> dict[int, np.ndarray]:
    if not item_ids:
        return {}
    rows = (
        await session.scalars(
            select(ItemEmbedding).where(
                ItemEmbedding.modality == MODALITY_VISUAL,
                ItemEmbedding.item_id.in_(item_ids),
            )
        )
    ).all()
    vectors: dict[int, np.ndarray] = {}
    for row in rows:
        try:
            parsed = json.loads(row.vector_json)
            vector = np.asarray(parsed, dtype=np.float32).ravel()
        except (TypeError, ValueError):
            continue
        if vector.size == 0:
            continue
        norm = float(np.linalg.norm(vector))
        if norm <= 1e-12:
            continue
        vectors[row.item_id] = vector / norm
    return vectors


def _visual_cosine(target_id: int, vectors: dict[int, np.ndarray]) -> dict[int, float]:
    target = vectors.get(target_id)
    if target is None:
        return {}
    scores: dict[int, float] = {}
    for item_id, vector in vectors.items():
        if item_id == target_id or vector.shape != target.shape:
            continue
        similarity = round(
            min(1.0, max(0.0, float(np.dot(target, vector)))), 4
        )
        if similarity > 0.0:
            scores[item_id] = similarity
    return scores


async def find_similar_items(
    session: AsyncSession,
    item_id: int,
    limit: int = 8,
    mode: SimilarityMode = "tags",
) -> list[tuple[Item, float]]:
    """Return up to *limit* items most similar to *item_id*.

    Scores are cosine similarities in ``[0.0, 1.0]`` rounded to four decimal
    places, ordered from most to least similar. The target item is excluded.
    """
    limit = max(0, int(limit))
    if limit == 0:
        return []

    if mode not in ("tags", "visual", "hybrid"):
        mode = "tags"

    items, records = await _load_candidates(session)
    if len(records) < 2:
        return []

    index_by_id = {item.id: index for index, item in enumerate(items)}
    target_index = index_by_id.get(item_id)
    if target_index is None:
        return []

    item_by_id = {item.id: item for item in items}

    tag_scores: dict[int, float]
    if mode in ("tags", "hybrid"):
        tag_scores = await _tag_similarities(session, items, records, target_index)
    else:
        tag_scores = {}

    visual_scores: dict[int, float] = {}
    visual_available = False
    if mode in ("visual", "hybrid"):
        vectors = await _load_visual_vectors(session, list(item_by_id))
        visual_available = item_id in vectors and bool(vectors)
        visual_scores = _visual_cosine(item_id, vectors)

    if mode == "tags":
        combined = dict(tag_scores)
    elif mode == "visual":
        combined = dict(visual_scores)
    else:
        combined = {}
        candidate_ids = set(tag_scores) | set(visual_scores)
        for candidate_id in candidate_ids:
            tag_score = tag_scores.get(candidate_id, 0.0)
            visual_score = visual_scores.get(candidate_id)
            if visual_available and visual_score is not None:
                score = TAG_WEIGHT * tag_score + VISUAL_WEIGHT * visual_score
            else:
                # Missing visual vector: smoothly fall back to tag similarity.
                score = tag_score
            rounded = round(min(1.0, max(0.0, float(score))), 4)
            if rounded > 0.0:
                combined[candidate_id] = rounded

    ranked: list[tuple[Item, float]] = [
        (item_by_id[candidate_id], similarity)
        for candidate_id, similarity in combined.items()
        if similarity > 0.0 and candidate_id in item_by_id
    ]
    ranked.sort(key=lambda pair: (-pair[1], pair[0].id))
    return ranked[:limit]


__all__ = ["SimilarityMode", "find_similar_items"]
