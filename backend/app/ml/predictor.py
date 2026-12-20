"""Probabilistic prediction, explanations, rules and recommendation rebuilds."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.sparse import issparse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.ml import registry
from app.ml.features import (
    EMPTY_TAG_TOKEN,
    MATRIX_COLUMNS,
    VISUAL_FEATURE_PREFIX,
    VISUAL_REASON_LABEL,
    ItemFeatureRecord,
    extract_feature_names,
    load_recommendation_samples,
    records_to_matrix,
)
from app.models import ItemRate, ModelVersion, PreferenceRule, RateType
from app.models.base import utcnow
from app.services.settings import as_bool, as_float, load_app_settings

logger = get_logger("ml.predictor")

MAX_POSITIVE_REASONS = 3
MAX_NEGATIVE_REASONS = 2
MAX_OCCLUSION_FEATURES = 16
BATCH_SIZE = 128


class NoActiveModelError(RuntimeError):
    """Raised when prediction is requested but no model is active."""


@dataclass(slots=True)
class Prediction:
    item_id: int
    score: float
    rate_value: int
    explain: list[dict[str, Any]] = field(default_factory=list)


async def load_active_model_version(session: AsyncSession) -> ModelVersion | None:
    """Return the newest active model version, if any."""
    return await session.scalar(
        select(ModelVersion)
        .where(ModelVersion.is_active.is_(True))
        .order_by(ModelVersion.id.desc())
        .limit(1)
    )


def load_pipeline(model_version: ModelVersion) -> Any:
    if not model_version.artifact_path:
        raise FileNotFoundError(f"Model {model_version.version} has no artifact")
    return registry.load_model(model_version.artifact_path)


def _positive_class_index(classes: Any) -> int:
    values = list(classes)
    try:
        return values.index(1)
    except ValueError:  # pragma: no cover - binary classifiers always have 1
        return len(values) - 1


def _row_components(matrix: Any, index: int) -> tuple[np.ndarray, np.ndarray]:
    if issparse(matrix):
        row = matrix.getrow(index)
        return row.indices, row.data
    values = np.asarray(matrix[index]).ravel()
    indices = np.nonzero(np.abs(values) > 1e-12)[0]
    return indices, values[indices]


def _format_reasons(
    names: list[str],
    indices: np.ndarray,
    contributions: np.ndarray,
) -> list[dict[str, Any]]:
    raw_pairs = [
        (names[int(index)], float(weight))
        for index, weight in zip(indices, contributions, strict=False)
        if abs(float(weight)) > 1e-9
    ]
    if not raw_pairs:
        return []

    # Collapse the dense visual embedding block into one readable reason so
    # dozens of raw dimensions do not flood the explanation list.
    visual_total = 0.0
    pairs: list[tuple[str, float]] = []
    for name, weight in raw_pairs:
        if name.startswith(VISUAL_FEATURE_PREFIX):
            visual_total += weight
        else:
            pairs.append((name, weight))
    if abs(visual_total) > 1e-9:
        pairs.append((VISUAL_REASON_LABEL, visual_total))
    if not pairs:
        return []

    positives = sorted(
        ((name, weight) for name, weight in pairs if weight > 0),
        key=lambda pair: pair[1],
        reverse=True,
    )[:MAX_POSITIVE_REASONS]
    negatives = sorted(
        ((name, weight) for name, weight in pairs if weight < 0),
        key=lambda pair: pair[1],
    )[:MAX_NEGATIVE_REASONS]

    reasons: list[dict[str, Any]] = []
    for name, weight in [*positives, *negatives]:
        if name == EMPTY_TAG_TOKEN or "__none__" in name:
            continue
        reasons.append({"feature": name, "weight": round(float(weight), 4)})
    return reasons


def _linear_explanations(
    matrix: Any,
    coefficients: np.ndarray,
    names: list[str],
) -> list[list[dict[str, Any]]]:
    reasons: list[list[dict[str, Any]]] = []
    for row_index in range(matrix.shape[0]):
        indices, values = _row_components(matrix, row_index)
        contributions = values * coefficients[indices]
        reasons.append(_format_reasons(names, indices, contributions))
    return reasons


def _occlusion_explanations(
    classifier: Any,
    matrix: Any,
    probabilities: np.ndarray,
    names: list[str],
) -> list[list[dict[str, Any]]]:
    """Approximate local contributions for non-linear models.

    Each active feature is presented on its own (all other features zeroed) and
    compared with a neutral 0.5 probability. This works for trees and naive
    Bayes alike and always yields directionally meaningful reasons, even when
    a tree happens to split on a different feature than the one being
    explained.
    """
    reasons: list[list[dict[str, Any]]] = []
    for row_index in range(matrix.shape[0]):
        indices, values = _row_components(matrix, row_index)
        if len(indices) == 0:
            reasons.append([])
            continue

        order = np.argsort(np.abs(values))[::-1][:MAX_OCCLUSION_FEATURES]
        selected = indices[order]
        row = np.asarray(matrix[row_index].toarray() if issparse(matrix) else matrix[row_index])
        row = row.ravel()

        presence = np.zeros((len(selected), row.shape[0]), dtype=float)
        for offset, feature_index in enumerate(selected):
            presence[offset, feature_index] = row[feature_index]

        try:
            positive_index = _positive_class_index(classifier.classes_)
            scores = classifier.predict_proba(presence)[:, positive_index]
        except Exception:  # pragma: no cover - model without usable probabilities
            logger.debug("Failed to compute occlusion explanations", exc_info=True)
            reasons.append([])
            continue

        contributions = np.asarray(scores, dtype=float) - 0.5
        reasons.append(_format_reasons(names, selected, contributions))
    return reasons


def generate_explanations(
    pipeline: Any,
    matrix: Any,
    probabilities: np.ndarray,
) -> list[list[dict[str, Any]]]:
    """Return per-item top positive/negative feature contributions."""
    from sklearn.linear_model import LogisticRegression

    try:
        transformer = pipeline.named_steps["features"]
        classifier = pipeline.named_steps["clf"]
        transformed = transformer.transform(matrix)
        names = extract_feature_names(pipeline)
    except Exception:  # pragma: no cover - defensive for custom artifacts
        logger.debug("Failed to prepare explanation features", exc_info=True)
        return [[] for _ in range(matrix.shape[0])]

    if isinstance(classifier, LogisticRegression):
        coefficients = np.asarray(classifier.coef_)[0]
        return _linear_explanations(transformed, coefficients, names)
    return _occlusion_explanations(classifier, transformed, probabilities, names)


def _pipeline_visual_dim(pipeline: Any) -> int:
    """Infer the number of visual feature columns expected by a pipeline.

    Old v1.2 artifacts expect only the four base columns (returns ``0``), while
    v1.3 pipelines trained with cover embeddings expect ``4 + visual_dim``.
    """
    try:
        transformer = pipeline.named_steps["features"]
    except Exception:  # pragma: no cover - defensive for custom artifacts
        transformer = None
    if transformer is not None:
        transformers = getattr(transformer, "transformers_", None)
        if transformers:
            for name, _trans, columns in transformers:
                if name == "visual":
                    try:
                        return len(columns)
                    except TypeError:  # pragma: no cover - defensive
                        break
        n_features = getattr(transformer, "n_features_in_", None)
        if (
            isinstance(n_features, (int, np.integer))
            and int(n_features) > len(MATRIX_COLUMNS)
        ):
            return int(n_features) - len(MATRIX_COLUMNS)
    n_features = getattr(pipeline, "n_features_in_", None)
    if (
        isinstance(n_features, (int, np.integer))
        and int(n_features) > len(MATRIX_COLUMNS)
    ):
        return int(n_features) - len(MATRIX_COLUMNS)
    return 0


def predict_batch(
    pipeline: Any,
    records: list[ItemFeatureRecord],
    *,
    threshold: float = 0.5,
) -> list[Prediction]:
    """Score a batch of records and build explanations (CPU bound)."""
    if not records:
        return []

    visual_dim = _pipeline_visual_dim(pipeline)
    matrix = records_to_matrix(records, visual_dim=visual_dim)
    probabilities = np.asarray(pipeline.predict_proba(matrix), dtype=float)
    positive_index = _positive_class_index(pipeline.classes_)
    scores = probabilities[:, positive_index]
    explanations = generate_explanations(pipeline, matrix, scores)

    return [
        Prediction(
            item_id=record.item_id,
            score=float(score),
            rate_value=1 if float(score) >= threshold else 0,
            explain=explanation,
        )
        for record, score, explanation in zip(records, scores, explanations, strict=False)
    ]


def apply_rules(
    record: ItemFeatureRecord,
    prediction: Prediction,
    rules: list[PreferenceRule],
) -> Prediction:
    """Fuse whitelist/blacklist rules into a model prediction."""
    tags = record.tag_set
    whitelist_hit = False
    blacklist_hit = False

    for rule in rules:
        if rule.target_type == "series_prefix":
            matched = (record.series_prefix or "") == rule.target_value
        else:
            matched = f"{rule.target_type}:{rule.target_value}" in tags
        if not matched:
            continue

        feature = f"rule:{rule.rule_type}:{rule.target_type}:{rule.target_value}"
        if rule.rule_type == "whitelist":
            whitelist_hit = True
            prediction.explain.insert(0, {"feature": feature, "weight": 1.0})
        elif rule.rule_type == "blacklist":
            blacklist_hit = True
            prediction.explain.insert(0, {"feature": feature, "weight": -1.0})

    if whitelist_hit:
        prediction.score = max(prediction.score, 0.95)
        prediction.rate_value = 1
    if blacklist_hit:
        prediction.score = min(prediction.score, 0.05)
        prediction.rate_value = 0
    return prediction


async def _load_rules(session: AsyncSession) -> list[PreferenceRule]:
    return list(
        (
            await session.scalars(
                select(PreferenceRule).where(PreferenceRule.enabled.is_(True))
            )
        ).all()
    )


async def _existing_rates(
    session: AsyncSession, item_ids: list[int]
) -> dict[int, ItemRate]:
    if not item_ids:
        return {}
    rows = (
        await session.scalars(select(ItemRate).where(ItemRate.item_id.in_(item_ids)))
    ).all()
    return {rate.item_id: rate for rate in rows}


async def recommend_items(
    session: AsyncSession,
    *,
    recompute_existing: bool = False,
    threshold: float | None = None,
    model_version: ModelVersion | None = None,
    progress: Any | None = None,
) -> dict[str, Any]:
    """Predict and persist system recommendations.

    User ratings are never modified. With ``recompute_existing=True`` items
    that already have a system recommendation are rescored too; otherwise
    only items without any rating row are processed.
    """
    version = model_version or await load_active_model_version(session)
    if version is None:
        raise NoActiveModelError("No active model version; train a model first")

    settings = await load_app_settings(session)
    if threshold is None:
        threshold = as_float(settings.get("ml.recommend_threshold"), 0.5)
    use_external_tags = as_bool(settings.get("ml.use_external_tags"), True)

    pipeline = await asyncio.to_thread(load_pipeline, version)
    records = await load_recommendation_samples(
        session,
        recompute_existing=recompute_existing,
        use_external_tags=use_external_tags,
    )
    rules = await _load_rules(session)

    if progress is not None:
        await progress.update(
            progress=0,
            total=len(records),
            message=f"Scoring {len(records)} items",
        )

    created = 0
    updated = 0
    skipped = 0
    now = utcnow()

    for start in range(0, len(records), BATCH_SIZE):
        chunk = records[start : start + BATCH_SIZE]
        predictions = await asyncio.to_thread(
            predict_batch, pipeline, chunk, threshold=threshold
        )
        predictions = [
            apply_rules(record, prediction, rules)
            for record, prediction in zip(chunk, predictions, strict=False)
        ]

        existing = await _existing_rates(session, [record.item_id for record in chunk])
        for prediction in predictions:
            rate = existing.get(prediction.item_id)
            if rate is not None and rate.rate_type == int(RateType.USER_RATE):
                skipped += 1
                continue

            explain_json = json.dumps(prediction.explain, ensure_ascii=False)
            if rate is None:
                session.add(
                    ItemRate(
                        item_id=prediction.item_id,
                        rate_type=int(RateType.SYSTEM_RATE),
                        rate_value=prediction.rate_value,
                        score=prediction.score,
                        explain_json=explain_json,
                        model_version_id=version.id,
                        rated_at=now,
                    )
                )
                created += 1
            else:
                rate.rate_type = int(RateType.SYSTEM_RATE)
                rate.rate_value = prediction.rate_value
                rate.score = prediction.score
                rate.explain_json = explain_json
                rate.model_version_id = version.id
                rate.rated_at = now
                updated += 1

        await session.commit()
        if progress is not None:
            processed = min(start + len(chunk), len(records))
            await progress.update(
                progress=processed,
                total=len(records),
                message=f"Scored {processed}/{len(records)} items",
            )

    result = {
        "predicted": created + updated,
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "threshold": threshold,
        "model_version_id": version.id,
        "model_version": version.version,
    }
    logger.info("Recommendation run finished: %s", result)
    return result


__all__ = [
    "NoActiveModelError",
    "Prediction",
    "apply_rules",
    "generate_explanations",
    "load_active_model_version",
    "load_pipeline",
    "predict_batch",
    "recommend_items",
]
