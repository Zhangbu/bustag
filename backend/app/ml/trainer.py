"""Multi-model training, cross-validation and model registration."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import numpy as np
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.ml import registry
from app.ml.features import (
    ItemFeatureRecord,
    build_feature_transformer,
    build_pipeline,
    records_to_matrix,
    to_dense,
)
from app.models import ModelVersion

logger = get_logger("ml.trainer")

MIN_TRAIN_NUM = 50
MIN_CLASS_SAMPLES = 5
MIN_VISUAL_SAMPLES = 5
RANDOM_STATE = 42
CV_FOLDS = 5

CANDIDATE_LABELS = {
    "logistic_regression": "LogisticRegression",
    "hist_gradient_boosting": "HistGradientBoostingClassifier",
    "complement_nb": "ComplementNB",
}


@dataclass(slots=True)
class TrainingResult:
    """Outcome of a synchronous training run."""

    version: str
    artifact_path: str
    candidate_name: str
    model_name: str
    sample_count: int
    positive_count: int
    negative_count: int
    precision: float | None
    recall: float | None
    f1: float | None
    roc_auc: float | None
    cv_folds: int
    candidates: list[dict[str, Any]]
    time_decay_half_life_days: float = 180.0
    strength_weighting_enabled: bool = False
    visual_features_enabled: bool = False
    visual_dim: int = 0
    visual_coverage: float = 0.0
    external_tags_enabled: bool = False
    skip_negative_count: int = 0
    pipeline: Any = field(repr=False, default=None)

    def metrics_payload(self) -> dict[str, Any]:
        return {
            "selection": {
                "criterion": ["f1", "roc_auc"],
                "best": self.candidate_name,
                "cv_folds": self.cv_folds,
            },
            "time_decay_half_life_days": self.time_decay_half_life_days,
            "time_decay_enabled": self.time_decay_half_life_days > 0,
            "strength_weighting_enabled": self.strength_weighting_enabled,
            "visual_features_enabled": self.visual_features_enabled,
            "visual_dim": self.visual_dim,
            "visual_coverage": self.visual_coverage,
            "external_tags_enabled": self.external_tags_enabled,
            "skip_negative_count": self.skip_negative_count,
            "candidates": self.candidates,
        }

    def as_dict(self) -> dict[str, Any]:
        """JSON-friendly summary (excludes the in-memory pipeline)."""
        return {
            "version": self.version,
            "artifact_path": self.artifact_path,
            "candidate": self.candidate_name,
            "model_name": self.model_name,
            "sample_count": self.sample_count,
            "positive_count": self.positive_count,
            "negative_count": self.negative_count,
            "precision": self.precision,
            "recall": self.recall,
            "f1": self.f1,
            "roc_auc": self.roc_auc,
            "cv_folds": self.cv_folds,
            "time_decay_half_life_days": self.time_decay_half_life_days,
            "strength_weighting_enabled": self.strength_weighting_enabled,
            "visual_features_enabled": self.visual_features_enabled,
            "visual_dim": self.visual_dim,
            "visual_coverage": self.visual_coverage,
            "external_tags_enabled": self.external_tags_enabled,
            "skip_negative_count": self.skip_negative_count,
            "candidates": self.candidates,
        }


def build_candidates(
    *,
    visual_dim: int = 0,
    use_visual: bool = False,
) -> dict[str, Any]:
    """Create fresh candidate pipelines for one training run."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.naive_bayes import ComplementNB
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import FunctionTransformer

    logistic = build_pipeline(
        LogisticRegression(
            class_weight="balanced",
            max_iter=1000,
            random_state=RANDOM_STATE,
        ),
        scale_numeric=True,
        visual_dim=visual_dim,
        use_visual=use_visual,
    )

    hist_numeric = build_feature_transformer(
        scale_numeric=True,
        visual_dim=visual_dim,
        use_visual=use_visual,
    )
    hist_gb = Pipeline(
        [
            ("features", hist_numeric),
            (
                "dense",
                FunctionTransformer(to_dense, accept_sparse=True, validate=False),
            ),
            (
                "clf",
                HistGradientBoostingClassifier(
                    max_iter=150,
                    learning_rate=0.1,
                    random_state=RANDOM_STATE,
                ),
            ),
        ]
    )

    complement = build_pipeline(
        ComplementNB(),
        scale_numeric=False,
        visual_dim=visual_dim,
        use_visual=use_visual,
        non_negative_visual=True,
    )

    return {
        "logistic_regression": logistic,
        "hist_gradient_boosting": hist_gb,
        "complement_nb": complement,
    }


def validate_training_set(
    y: np.ndarray,
    *,
    min_samples: int = MIN_TRAIN_NUM,
) -> tuple[int, int, int]:
    """Validate sample counts and return ``(n_splits, negative, positive)``."""
    total = int(len(y))
    if total < min_samples:
        raise ValueError(
            f"Not enough training samples: got {total}, need at least {min_samples}. "
            "Label more items before training."
        )

    positive = int(np.count_nonzero(y == 1))
    negative = int(np.count_nonzero(y == 0))
    if positive < MIN_CLASS_SAMPLES or negative < MIN_CLASS_SAMPLES:
        raise ValueError(
            "Both classes need at least "
            f"{MIN_CLASS_SAMPLES} samples (liked={positive}, disliked={negative})."
        )

    n_splits = min(CV_FOLDS, positive, negative)
    if n_splits < 2:  # pragma: no cover - guarded by the check above
        raise ValueError("Not enough samples to build a cross-validation split")
    return n_splits, negative, positive


def _naive_datetime(value: datetime) -> datetime:
    """Normalise aware datetimes to naive UTC so ages compare consistently."""
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def compute_time_decay_weights(
    records: list[ItemFeatureRecord],
    half_life_days: float = 180.0,
    now: datetime | None = None,
) -> np.ndarray | None:
    """Return per-sample weights that decay with the rating's age.

    ``w = max(0.1, 0.5 ** (age_days / half_life_days))``. A non-positive
    half-life disables weighting (returns ``None``). Records without a
    ``rated_at`` timestamp keep weight ``1.0``.
    """
    if half_life_days <= 0:
        return None

    reference = _naive_datetime(now) if now is not None else datetime.now()
    half_life = float(half_life_days)
    weights = np.ones(len(records), dtype=float)
    for index, record in enumerate(records):
        if record.rated_at is None:
            continue
        age_days = max(
            0.0,
            (reference - _naive_datetime(record.rated_at)).total_seconds() / 86400.0,
        )
        weights[index] = max(0.1, 0.5 ** (age_days / half_life))
    return weights


def _strength_weights(records: list[ItemFeatureRecord]) -> np.ndarray:
    return np.asarray(
        [max(1, int(record.strength or 1)) for record in records],
        dtype=float,
    )


def compute_sample_weights(
    records: list[ItemFeatureRecord],
    half_life_days: float = 180.0,
    now: datetime | None = None,
) -> np.ndarray | None:
    """Combine time-decay, rating-strength and explicit override weights.

    ``strength=2`` (favourite / strongest signal) doubles a sample's weight.
    ``sample_weight_override`` (used for implicit skip weak negatives) takes
    precedence over time-decay and strength for that sample, while explicit
    ratings keep their own weights. Returns ``None`` when no weighting
    mechanism is active.
    """
    time_weights = compute_time_decay_weights(records, half_life_days, now)
    strengths = _strength_weights(records)
    has_strength = bool(np.any(strengths > 1.0))

    if time_weights is None:
        weights = strengths if has_strength else None
    elif has_strength:
        weights = time_weights * strengths
    else:
        weights = time_weights

    overrides = [
        (index, float(record.sample_weight_override))
        for index, record in enumerate(records)
        if record.sample_weight_override is not None
    ]
    if not overrides:
        return weights

    if weights is None:
        weights = np.ones(len(records), dtype=float)
    else:
        weights = np.asarray(weights, dtype=float).copy()
    for index, value in overrides:
        weights[index] = value
    return weights


def _evaluate_candidate(
    name: str,
    pipeline: Any,
    features: np.ndarray,
    y: np.ndarray,
    n_splits: int,
    *,
    sample_weight: np.ndarray | None = None,
) -> dict[str, Any]:
    from sklearn.model_selection import StratifiedKFold, cross_validate

    cv = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=RANDOM_STATE)
    scoring = {
        "precision": "precision",
        "recall": "recall",
        "f1": "f1",
        "roc_auc": "roc_auc",
    }
    classifier_name = pipeline.named_steps["clf"].__class__.__name__
    params = (
        {"clf__sample_weight": sample_weight}
        if sample_weight is not None
        else None
    )
    try:
        scores = cross_validate(
            pipeline,
            features,
            y,
            cv=cv,
            scoring=scoring,
            n_jobs=1,
            params=params,
            error_score="raise",
        )
    except Exception as exc:  # pragma: no cover - defensive per-candidate isolation
        logger.warning("Candidate %s failed cross-validation: %s", name, exc)
        return {
            "name": name,
            "model": classifier_name,
            "error": f"{type(exc).__name__}: {exc}",
            "precision": None,
            "recall": None,
            "f1": None,
            "roc_auc": None,
        }

    result: dict[str, Any] = {
        "name": name,
        "model": classifier_name,
        "error": None,
    }
    for metric in ("precision", "recall", "f1", "roc_auc"):
        values = np.asarray(scores[f"test_{metric}"], dtype=float)
        result[metric] = float(np.mean(values))
    result["folds"] = n_splits
    return result


def select_best(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    """Pick the candidate with the highest F1, breaking ties on ROC AUC."""
    usable = [candidate for candidate in candidates if candidate.get("f1") is not None]
    if not usable:
        raise ValueError("All candidate models failed training; check the dataset")
    return max(
        usable,
        key=lambda candidate: (
            float(candidate["f1"]),
            float(candidate.get("roc_auc") or 0.0),
        ),
    )


def _new_version() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return f"v{stamp}-{uuid4().hex[:6]}"


def _detect_visual_dim(records: list[ItemFeatureRecord]) -> tuple[int, int]:
    """Return ``(majority_dim, valid_count)`` for non-zero visual vectors."""
    dims: Counter[int] = Counter()
    for record in records:
        vector = record.visual_vector
        if not vector:
            continue
        try:
            values = np.asarray(vector, dtype=float).ravel()
        except (TypeError, ValueError):
            continue
        if values.size == 0:
            continue
        if not np.all(np.isfinite(values)):
            continue
        if not np.any(np.abs(values) > 1e-12):
            continue
        dims[int(values.size)] += 1
    if not dims:
        return 0, 0
    dim, count = max(dims.items(), key=lambda pair: (pair[1], pair[0]))
    return dim, count


def run_training(
    records: list[ItemFeatureRecord],
    *,
    min_samples: int = MIN_TRAIN_NUM,
    model_dir: Any | None = None,
    half_life_days: float = 180.0,
    use_visual_features: bool = True,
    external_tags_enabled: bool | None = None,
    skip_negative_count: int | None = None,
) -> TrainingResult:
    """Train, cross-validate, select and export the best candidate.

    This function is CPU bound and intentionally synchronous; callers should
    run it inside :func:`asyncio.to_thread`.
    """
    if not records:
        raise ValueError("No training samples found. Label some items first.")

    y = np.asarray([int(record.label or 0) for record in records], dtype=int)
    n_splits, negative, positive = validate_training_set(y, min_samples=min_samples)

    detected_dim, valid_visual_count = _detect_visual_dim(records)
    visual_enabled = bool(
        use_visual_features
        and detected_dim > 0
        and valid_visual_count >= MIN_VISUAL_SAMPLES
    )
    visual_dim = detected_dim if visual_enabled else 0
    visual_coverage = (
        round(valid_visual_count / len(records), 4) if records else 0.0
    )
    if external_tags_enabled is None:
        external_tags_enabled = any(record.external_tags for record in records)
    if skip_negative_count is None:
        skip_negative_count = sum(
            1 for record in records if record.sample_weight_override is not None
        )

    features = records_to_matrix(records, visual_dim=visual_dim)
    strength_weighting = any(int(record.strength or 1) > 1 for record in records)
    sample_weight = compute_sample_weights(records, half_life_days)

    candidates = [
        _evaluate_candidate(
            name,
            pipeline,
            features,
            y,
            n_splits,
            sample_weight=sample_weight,
        )
        for name, pipeline in build_candidates(
            visual_dim=visual_dim, use_visual=visual_enabled
        ).items()
    ]
    best = select_best(candidates)

    pipeline = build_candidates(
        visual_dim=visual_dim, use_visual=visual_enabled
    )[best["name"]]
    if sample_weight is not None:
        pipeline.fit(features, y, clf__sample_weight=sample_weight)
    else:
        pipeline.fit(features, y)

    version = _new_version()
    path = registry.save_model(pipeline, version, directory=model_dir)

    return TrainingResult(
        version=version,
        artifact_path=str(path),
        candidate_name=best["name"],
        model_name=CANDIDATE_LABELS.get(best["name"], best["name"]),
        sample_count=len(records),
        positive_count=positive,
        negative_count=negative,
        precision=best.get("precision"),
        recall=best.get("recall"),
        f1=best.get("f1"),
        roc_auc=best.get("roc_auc"),
        cv_folds=n_splits,
        candidates=candidates,
        time_decay_half_life_days=float(half_life_days),
        strength_weighting_enabled=strength_weighting,
        visual_features_enabled=visual_enabled,
        visual_dim=visual_dim,
        visual_coverage=visual_coverage,
        external_tags_enabled=bool(external_tags_enabled),
        skip_negative_count=int(skip_negative_count),
        pipeline=pipeline,
    )


async def register_model(
    session: AsyncSession,
    result: TrainingResult,
) -> ModelVersion:
    """Persist *result* and make it the only active model version."""
    await session.execute(update(ModelVersion).values(is_active=False))
    model = ModelVersion(
        name=result.model_name,
        version=result.version,
        artifact_path=result.artifact_path,
        sample_count=result.sample_count,
        positive_count=result.positive_count,
        negative_count=result.negative_count,
        precision=result.precision,
        recall=result.recall,
        f1=result.f1,
        roc_auc=result.roc_auc,
        metrics_json=json.dumps(result.metrics_payload(), ensure_ascii=False),
        is_active=True,
    )
    session.add(model)
    await session.commit()
    await session.refresh(model)
    return model


__all__ = [
    "CANDIDATE_LABELS",
    "CV_FOLDS",
    "MIN_CLASS_SAMPLES",
    "MIN_TRAIN_NUM",
    "MIN_VISUAL_SAMPLES",
    "TrainingResult",
    "build_candidates",
    "compute_sample_weights",
    "compute_time_decay_weights",
    "register_model",
    "run_training",
    "select_best",
    "validate_training_set",
]
