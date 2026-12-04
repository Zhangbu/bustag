"""Multi-model training, selection and artifact tests."""

from __future__ import annotations

import pickle
from dataclasses import replace

import joblib
import numpy as np
import pytest
from app.ml import registry
from app.ml.features import records_to_matrix
from app.ml.trainer import (
    TrainingResult,
    build_candidates,
    run_training,
    select_best,
    validate_training_set,
)
from helpers import synthetic_records


async def test_run_training_selects_best_and_exports(data_dir) -> None:
    records = synthetic_records(72)
    result = run_training(records, min_samples=50)

    assert isinstance(result, TrainingResult)
    assert result.sample_count == 72
    assert result.positive_count == 36
    assert result.negative_count == 36
    assert result.cv_folds == 5
    assert result.version.startswith("v")

    names = {candidate["name"] for candidate in result.candidates}
    assert names == {"logistic_regression", "hist_gradient_boosting", "complement_nb"}
    assert all(candidate["error"] is None for candidate in result.candidates)
    for candidate in result.candidates:
        for metric in ("precision", "recall", "f1", "roc_auc"):
            assert 0.0 <= candidate[metric] <= 1.0

    best_f1 = max(candidate["f1"] for candidate in result.candidates)
    assert result.f1 == pytest.approx(best_f1)
    assert result.metrics_payload()["selection"]["best"] == result.candidate_name

    artifact = registry.artifact_path(result.version)
    assert artifact.is_file()
    assert result.artifact_path == str(artifact)

    pipeline = joblib.load(artifact)
    matrix = records_to_matrix(records[:3])
    probabilities = pipeline.predict_proba(matrix)
    assert probabilities.shape == (3, 2)


def test_training_rejects_too_few_samples(data_dir) -> None:
    with pytest.raises(ValueError, match="at least 50"):
        run_training(synthetic_records(20), min_samples=50)

    with pytest.raises(ValueError, match="at least 80"):
        run_training(synthetic_records(72), min_samples=80)


def test_training_rejects_single_class_imbalance(data_dir) -> None:
    records = [replace(record, label=1 if index < 68 else 0) for index, record in enumerate(synthetic_records(72))]
    with pytest.raises(ValueError, match="at least 5 samples"):
        validate_training_set(np.asarray([record.label for record in records]))


def test_select_best_tie_breaks_on_roc_auc() -> None:
    candidates = [
        {"name": "a", "f1": 0.8, "roc_auc": 0.7},
        {"name": "b", "f1": 0.8, "roc_auc": 0.9},
        {"name": "c", "f1": 0.7, "roc_auc": 0.99},
    ]
    assert select_best(candidates)["name"] == "b"


def test_candidates_are_serializable_and_distinct() -> None:
    candidates = build_candidates()
    assert set(candidates) == {
        "logistic_regression",
        "hist_gradient_boosting",
        "complement_nb",
    }
    for pipeline in candidates.values():
        pickle.dumps(pipeline)
