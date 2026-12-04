"""Multi-model training, cross-validation and model registration."""

from __future__ import annotations

import json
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
    pipeline: Any = field(repr=False, default=None)

    def metrics_payload(self) -> dict[str, Any]:
        return {
            "selection": {
                "criterion": ["f1", "roc_auc"],
                "best": self.candidate_name,
                "cv_folds": self.cv_folds,
            },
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
            "candidates": self.candidates,
        }


def build_candidates() -> dict[str, Any]:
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
    )

    hist_numeric = build_feature_transformer(scale_numeric=True)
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

    complement = build_pipeline(ComplementNB(), scale_numeric=False)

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


def _evaluate_candidate(
    name: str,
    pipeline: Any,
    features: np.ndarray,
    y: np.ndarray,
    n_splits: int,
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
    try:
        scores = cross_validate(
            pipeline,
            features,
            y,
            cv=cv,
            scoring=scoring,
            n_jobs=1,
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


def run_training(
    records: list[ItemFeatureRecord],
    *,
    min_samples: int = MIN_TRAIN_NUM,
    model_dir: Any | None = None,
) -> TrainingResult:
    """Train, cross-validate, select and export the best candidate.

    This function is CPU bound and intentionally synchronous; callers should
    run it inside :func:`asyncio.to_thread`.
    """
    if not records:
        raise ValueError("No training samples found. Label some items first.")

    y = np.asarray([int(record.label or 0) for record in records], dtype=int)
    n_splits, negative, positive = validate_training_set(y, min_samples=min_samples)
    features = records_to_matrix(records)

    candidates = [
        _evaluate_candidate(name, pipeline, features, y, n_splits)
        for name, pipeline in build_candidates().items()
    ]
    best = select_best(candidates)

    pipeline = build_candidates()[best["name"]]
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
    "TrainingResult",
    "build_candidates",
    "register_model",
    "run_training",
    "select_best",
    "validate_training_set",
]
