"""Multi-model training, selection and artifact tests."""

from __future__ import annotations

import pickle
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import joblib
import numpy as np
import pytest
from app.ml import registry
from app.ml.features import load_training_samples, records_to_matrix
from app.ml.trainer import (
    TrainingResult,
    build_candidates,
    compute_sample_weights,
    compute_time_decay_weights,
    run_training,
    select_best,
    validate_training_set,
)
from app.models import RateType, RateValue
from helpers import add_rate, create_item, synthetic_records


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


def test_compute_time_decay_weights_prefers_recent_samples() -> None:
    now = datetime(2026, 1, 1, 12, 0, 0)
    records = [
        replace(record, rated_at=now - timedelta(days=offset))
        for record, offset in zip(
            synthetic_records(4),
            (0, 180, 900, 0),
            strict=True,
        )
    ]
    records[3] = replace(records[3], rated_at=None)

    weights = compute_time_decay_weights(records, half_life_days=180, now=now)
    assert weights is not None
    assert weights[0] == pytest.approx(1.0)
    assert weights[1] == pytest.approx(0.5)
    assert weights[2] == pytest.approx(0.1)  # floor
    assert weights[3] == pytest.approx(1.0)  # no timestamp
    assert weights[0] > weights[1] > weights[2]
    assert np.all(weights >= 0.1)


def test_compute_time_decay_weights_can_be_disabled() -> None:
    records = synthetic_records(4)
    assert compute_time_decay_weights(records, half_life_days=0) is None
    assert compute_time_decay_weights(records, half_life_days=-1) is None


def test_compute_time_decay_weights_handles_aware_and_naive_datetimes() -> None:
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    records = [
        replace(record, rated_at=datetime(2025, 7, 5, tzinfo=timezone.utc))
        for record in synthetic_records(2)
    ]
    # Mix in a naive timestamp; it must not raise.
    records[1] = replace(records[1], rated_at=datetime(2025, 7, 5))
    weights = compute_time_decay_weights(records, half_life_days=180, now=now)
    assert weights is not None
    assert weights[0] == pytest.approx(0.5, abs=1e-6)
    assert weights[1] == pytest.approx(0.5, abs=1e-6)


def test_weighted_training_supports_all_candidate_models(data_dir) -> None:
    now = datetime.now()
    records = [
        replace(record, rated_at=now - timedelta(days=(index % 12) * 30))
        for index, record in enumerate(synthetic_records(72))
    ]

    result = run_training(records, min_samples=50, half_life_days=180)
    assert all(candidate["error"] is None for candidate in result.candidates)
    assert {candidate["name"] for candidate in result.candidates} == {
        "logistic_regression",
        "hist_gradient_boosting",
        "complement_nb",
    }
    assert result.time_decay_half_life_days == 180
    metrics = result.metrics_payload()
    assert metrics["time_decay_half_life_days"] == 180
    assert metrics["time_decay_enabled"] is True


def test_compute_sample_weights_multiplies_strength() -> None:
    now = datetime(2026, 1, 1, 12, 0, 0)
    records = [
        replace(
            record,
            rated_at=now - timedelta(days=offset),
            strength=strength,
        )
        for record, offset, strength in zip(
            synthetic_records(4),
            (0, 180, 900, 0),
            (2, 2, 2, 1),
            strict=True,
        )
    ]

    weights = compute_sample_weights(records, half_life_days=180, now=now)
    assert weights is not None
    assert weights[0] == pytest.approx(2.0)
    assert weights[1] == pytest.approx(1.0)
    assert weights[2] == pytest.approx(0.2)
    assert weights[3] == pytest.approx(1.0)


def test_compute_sample_weights_strength_only_and_disabled() -> None:
    now = datetime(2026, 1, 1, 12, 0, 0)
    strong = [
        replace(record, strength=2 if index == 0 else 1)
        for index, record in enumerate(synthetic_records(4))
    ]
    weights = compute_sample_weights(strong, half_life_days=0, now=now)
    assert weights is not None
    assert weights.tolist() == [2.0, 1.0, 1.0, 1.0]

    assert compute_sample_weights(synthetic_records(4), half_life_days=0) is None
    assert compute_sample_weights(synthetic_records(4), half_life_days=-1) is None


def test_run_training_with_strength_only_weights(data_dir) -> None:
    records = [
        replace(record, strength=2 if index % 4 == 0 else 1)
        for index, record in enumerate(synthetic_records(72))
    ]

    result = run_training(records, min_samples=50, half_life_days=0)
    assert all(candidate["error"] is None for candidate in result.candidates)
    assert result.strength_weighting_enabled is True
    metrics = result.metrics_payload()
    assert metrics["strength_weighting_enabled"] is True
    assert metrics["time_decay_enabled"] is False


async def test_load_training_samples_includes_strength(db_session) -> None:
    item = await create_item(db_session, "MLSTR-001", tags={"star": ["Alice"]})
    rate = await add_rate(
        db_session,
        item,
        rate_type=int(RateType.USER_RATE),
        rate_value=int(RateValue.LIKE),
    )
    rate.strength = 2
    await db_session.commit()

    records = await load_training_samples(db_session)
    assert len(records) == 1
    assert records[0].strength == 2
