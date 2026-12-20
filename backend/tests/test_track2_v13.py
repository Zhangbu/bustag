"""v1.3 Track 2 tests: visual features, external embeddings, tags, skip feedback."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import numpy as np
import pytest
from app.core.database import AsyncSessionLocal
from app.ml import vision
from app.ml.features import (
    VISUAL_REASON_LABEL,
    ItemFeatureRecord,
    build_feature_transformer,
    build_pipeline,
    extract_feature_names,
    friendly_feature_name,
    load_new_unrated_samples,
    load_recommendation_samples,
    load_training_samples,
    load_unrated_samples,
    records_to_matrix,
)
from app.ml.predictor import _format_reasons, predict_batch
from app.ml.trainer import (
    compute_sample_weights,
    run_training,
)
from app.ml.vision import (
    PROVIDER_EXTERNAL,
    PROVIDER_LOCAL,
    VISUAL_VECTOR_DIM,
    extract_external_embedding,
    index_visual_embeddings,
)
from app.models import (
    ExternalActivity,
    ItemEmbedding,
    ItemInteraction,
    ItemTag,
    RateType,
    RateValue,
    Tag,
)
from app.services.settings import save_app_settings
from app.tasks import handlers
from helpers import (
    FakeTaskContext,
    add_rate,
    create_item,
    synthetic_records,
)
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import func, select


def _write_cover(path: Path, color: tuple[int, int, int] = (200, 40, 40)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (64, 48), color=color)
    image.save(path, format="JPEG")


def _visual_records(count: int = 72, dim: int = 4) -> list[ItemFeatureRecord]:
    records: list[ItemFeatureRecord] = []
    for index, record in enumerate(synthetic_records(count)):
        liked = record.label == 1
        base = np.zeros(dim, dtype=float)
        base[0 if liked else 1] = 1.0
        base[2] = (index % 7) / 10.0
        records.append(replace(record, visual_vector=base.tolist()))
    return records


# ---------------------------------------------------------------------------
# 3.1 Visual feature matrix, transformer and explainability
# ---------------------------------------------------------------------------
def test_records_to_matrix_visual_block_and_feature_names() -> None:
    records = [
        ItemFeatureRecord(
            item_id=1,
            fanhao="VIS-001",
            tags=["star:Alice"],
            length_minutes=90,
            release_year=2021,
            visual_vector=[0.1, 0.2, 0.3],
        ),
        ItemFeatureRecord(
            item_id=2,
            fanhao="VIS-002",
            tags=["genre:Drama"],
            length_minutes=120,
            release_year=2022,
            visual_vector=[0.4, 0.5],  # shorter: zero padded
        ),
        ItemFeatureRecord(
            item_id=3,
            fanhao="VIS-003",
            length_minutes=60,
            release_year=2020,
        ),  # missing: zeros
    ]

    base_matrix = records_to_matrix(records)
    assert base_matrix.shape == (3, 4)

    matrix = records_to_matrix(records, visual_dim=4)
    assert matrix.shape == (3, 8)
    assert [float(v) for v in matrix[0, 4:]] == pytest.approx([0.1, 0.2, 0.3, 0.0])
    assert [float(v) for v in matrix[1, 4:]] == pytest.approx([0.4, 0.5, 0.0, 0.0])
    assert [float(v) for v in matrix[2, 4:]] == pytest.approx([0.0, 0.0, 0.0, 0.0])

    assert friendly_feature_name("visual__x4") == "visual:__dim_4__"
    assert friendly_feature_name("visual__x6") == "visual:__dim_6__"

    from sklearn.linear_model import LogisticRegression

    pipeline = build_pipeline(
        LogisticRegression(max_iter=300),
        visual_dim=4,
        use_visual=True,
    )
    labels = np.asarray([1, 0, 1])
    pipeline.fit(matrix, labels)
    names = extract_feature_names(pipeline)
    visual_names = [name for name in names if name.startswith("visual:__dim_")]
    assert len(visual_names) == 4
    assert all(name.startswith("visual:__dim_") for name in visual_names)
    assert not any("visual__" in name for name in names)


def test_format_reasons_aggregates_visual_dimensions() -> None:
    names = [
        "visual:__dim_4__",
        "visual:__dim_5__",
        "visual:__dim_6__",
        "star:Alice",
    ]
    indices = np.asarray([0, 1, 2, 3])
    contributions = np.asarray([0.1, 0.2, 0.05, -0.5])

    reasons = _format_reasons(names, indices, contributions)
    visual_reasons = [
        reason for reason in reasons if reason["feature"] == VISUAL_REASON_LABEL
    ]
    assert len(visual_reasons) == 1
    assert visual_reasons[0]["weight"] == pytest.approx(0.35, abs=1e-4)
    assert not any(
        reason["feature"].startswith("visual:__dim_") for reason in reasons
    )
    assert any(reason["feature"] == "star:Alice" for reason in reasons)


def test_visual_pipeline_cross_validates_all_candidates_and_explains(
    data_dir,
) -> None:
    records = _visual_records(72, dim=4)
    # Exercise external-tag and skip metrics reporting on the same run.
    records[0] = replace(records[0], external_tags=["ext:missav"])
    records[1] = replace(records[1], sample_weight_override=0.35)
    records[3] = replace(records[3], sample_weight_override=0.35)

    result = run_training(records, min_samples=50)
    assert {candidate["name"] for candidate in result.candidates} == {
        "logistic_regression",
        "hist_gradient_boosting",
        "complement_nb",
    }
    assert all(candidate["error"] is None for candidate in result.candidates)
    metrics = result.metrics_payload()
    assert metrics["visual_features_enabled"] is True
    assert metrics["visual_dim"] == 4
    assert metrics["visual_coverage"] == pytest.approx(1.0)
    assert metrics["external_tags_enabled"] is True
    assert metrics["skip_negative_count"] == 2
    assert result.as_dict()["visual_features_enabled"] is True

    predictions = predict_batch(result.pipeline, records[:6])
    assert len(predictions) == 6
    assert all(0.0 <= prediction.score <= 1.0 for prediction in predictions)

    # Explicit logistic visual model yields an aggregated visual explanation.
    from sklearn.linear_model import LogisticRegression

    logistic = build_pipeline(
        LogisticRegression(max_iter=500),
        visual_dim=4,
        use_visual=True,
    )
    matrix = records_to_matrix(records, visual_dim=4)
    y = np.asarray([record.label for record in records])
    logistic.fit(matrix, y)
    explained = predict_batch(logistic, records[:4])
    assert all(prediction.explain for prediction in explained)
    for prediction in explained:
        features = [reason["feature"] for reason in prediction.explain]
        assert not any(feature.startswith("visual:__dim_") for feature in features)


def test_visual_features_disabled_below_minimum_samples(data_dir) -> None:
    records = synthetic_records(72)
    for index in range(4):
        records[index] = replace(records[index], visual_vector=[1.0, 0.0, 0.0])

    result = run_training(records, min_samples=50)
    metrics = result.metrics_payload()
    assert metrics["visual_features_enabled"] is False
    assert metrics["visual_dim"] == 0
    assert metrics["visual_coverage"] == pytest.approx(4 / 72, abs=1e-3)
    assert all(candidate["error"] is None for candidate in result.candidates)


def test_complement_nb_accepts_visual_features() -> None:
    from sklearn.naive_bayes import ComplementNB

    records = _visual_records(24, dim=3)
    matrix = records_to_matrix(records, visual_dim=3)
    y = np.asarray([record.label for record in records])
    pipeline = build_pipeline(
        ComplementNB(),
        scale_numeric=False,
        visual_dim=3,
        use_visual=True,
        non_negative_visual=True,
    )
    pipeline.fit(matrix, y)
    probabilities = pipeline.predict_proba(matrix)
    assert probabilities.shape == (24, 2)
    assert np.isfinite(probabilities).all()


# ---------------------------------------------------------------------------
# 3.1 Batch loaders: visual embeddings + external tag tokens
# ---------------------------------------------------------------------------
async def test_loaders_align_visual_vectors_and_inject_external_tags(
    db_session,
) -> None:
    item_a = await create_item(db_session, "LD-001", tags={"star": ["Alice"]})
    item_b = await create_item(db_session, "LD-002", tags={"star": ["Bob"]})
    item_c = await create_item(db_session, "LD-003", tags={"genre": ["Drama"]})
    item_d = await create_item(db_session, "LD-004", tags={"genre": ["Comedy"]})
    for item, label in ((item_a, 1), (item_b, 0), (item_c, 1), (item_d, 0)):
        await add_rate(
            db_session,
            item,
            rate_type=int(RateType.USER_RATE),
            rate_value=label,
        )

    db_session.add_all(
        [
            ItemEmbedding(
                item_id=item_a.id,
                modality="visual",
                provider=PROVIDER_LOCAL,
                dim=3,
                vector_json=json.dumps([1.0, 0.0, 0.0]),
            ),
            ItemEmbedding(
                item_id=item_b.id,
                modality="visual",
                provider=PROVIDER_LOCAL,
                dim=3,
                vector_json=json.dumps([0.0, 1.0, 0.0]),
            ),
            ItemEmbedding(
                item_id=item_c.id,
                modality="visual",
                provider=PROVIDER_LOCAL,
                dim=2,
                vector_json=json.dumps([1.0, 1.0]),
            ),
        ]
    )
    db_session.add_all(
        [
            ExternalActivity(
                platform="missav",
                activity_type="favorite",
                url="https://missav.com/dm1/ld-001",
                title="LD-001",
                fanhao="LD-001",
                matched_item_id=item_a.id,
                tags_json=json.dumps(
                    ["Chinese Subtitle", "uncensored"], ensure_ascii=False
                ),
            ),
            ExternalActivity(
                platform="pornhub",
                activity_type="watch",
                url="https://pornhub.com/view_video.php?viewkey=ld002",
                title="LD-002",
                fanhao="LD-002",
                matched_item_id=item_b.id,
                tags_json=json.dumps(["HD"]),
            ),
        ]
    )
    await db_session.commit()

    records = await load_training_samples(
        db_session,
        include_skips=False,
        use_external_tags=True,
    )
    by_id = {record.item_id: record for record in records}
    assert set(by_id) == {item_a.id, item_b.id, item_c.id, item_d.id}

    # Majority dimension is 3: matching vectors kept, mismatched/missing zeroed.
    assert by_id[item_a.id].visual_vector == pytest.approx([1.0, 0.0, 0.0])
    assert by_id[item_b.id].visual_vector == pytest.approx([0.0, 1.0, 0.0])
    assert by_id[item_c.id].visual_vector == pytest.approx([0.0, 0.0, 0.0])
    assert by_id[item_d.id].visual_vector == pytest.approx([0.0, 0.0, 0.0])

    assert {
        "ext:missav",
        "ext:favorite",
        "ext:chinese-subtitle",
        "ext:uncensored",
    } <= set(by_id[item_a.id].tags)
    assert set(by_id[item_a.id].external_tags) == {
        "ext:chinese-subtitle",
        "ext:favorite",
        "ext:missav",
        "ext:uncensored",
    }
    assert {"ext:pornhub", "ext:watch", "ext:hd"} <= set(by_id[item_b.id].tags)
    assert by_id[item_c.id].external_tags == []

    plain = await load_training_samples(
        db_session, include_skips=False, use_external_tags=False
    )
    plain_by_id = {record.item_id: record for record in plain}
    assert plain_by_id[item_a.id].external_tags == []
    assert not any(
        token.startswith("ext:") for token in plain_by_id[item_a.id].tags
    )
    # Visual vectors are still loaded regardless of external tag setting.
    assert plain_by_id[item_a.id].visual_vector == pytest.approx([1.0, 0.0, 0.0])

    # Unrated / new / recommendation loaders also enrich visual vectors.
    item_e = await create_item(db_session, "LD-005")
    db_session.add(
        ItemEmbedding(
            item_id=item_e.id,
            modality="visual",
            provider=PROVIDER_LOCAL,
            dim=3,
            vector_json=json.dumps([0.0, 0.0, 1.0]),
        )
    )
    await db_session.commit()

    for loader, kwargs in (
        (load_unrated_samples, {}),
        (load_new_unrated_samples, {}),
        (load_recommendation_samples, {"recompute_existing": False}),
    ):
        loaded = await loader(db_session, **kwargs)
        target = next(record for record in loaded if record.item_id == item_e.id)
        assert target.visual_vector == pytest.approx([0.0, 0.0, 1.0])


# ---------------------------------------------------------------------------
# 3.4 Skip weak negatives
# ---------------------------------------------------------------------------
async def test_skip_loader_and_sample_weights(db_session) -> None:
    liked = await create_item(db_session, "SKP-001", tags={"star": ["Alice"]})
    await add_rate(
        db_session,
        liked,
        rate_type=int(RateType.USER_RATE),
        rate_value=int(RateValue.LIKE),
    )
    skipped = await create_item(db_session, "SKP-002", tags={"star": ["Bob"]})
    below = await create_item(db_session, "SKP-003", tags={"star": ["Carol"]})
    rated_skip = await create_item(db_session, "SKP-004", tags={"star": ["Dave"]})
    await add_rate(
        db_session,
        rated_skip,
        rate_type=int(RateType.USER_RATE),
        rate_value=int(RateValue.DISLIKE),
    )
    system_only = await create_item(db_session, "SKP-005", tags={"star": ["Eve"]})
    await add_rate(
        db_session,
        system_only,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.7,
    )
    db_session.add_all(
        [
            ItemInteraction(item_id=skipped.id, interaction_type="skip", count=2),
            ItemInteraction(item_id=below.id, interaction_type="skip", count=1),
            ItemInteraction(
                item_id=rated_skip.id, interaction_type="skip", count=5
            ),
            ItemInteraction(
                item_id=system_only.id, interaction_type="skip", count=3
            ),
        ]
    )
    await db_session.commit()

    with_skips = await load_training_samples(
        db_session,
        include_skips=True,
        skip_threshold=2,
        skip_weight=0.35,
        use_external_tags=False,
    )
    by_id = {record.item_id: record for record in with_skips}
    assert set(by_id) == {liked.id, skipped.id, system_only.id, rated_skip.id}
    assert by_id[liked.id].sample_weight_override is None
    assert by_id[skipped.id].label == 0
    assert by_id[skipped.id].sample_weight_override == pytest.approx(0.35)
    assert by_id[system_only.id].label == 0
    assert by_id[system_only.id].sample_weight_override == pytest.approx(0.35)
    assert below.id not in by_id
    # Explicit USER_RATE always wins: kept as its own rating, never overridden.
    assert by_id[rated_skip.id].sample_weight_override is None
    assert by_id[rated_skip.id].label == int(RateValue.DISLIKE)

    without_skips = await load_training_samples(
        db_session, include_skips=False, use_external_tags=False
    )
    assert {record.item_id for record in without_skips} == {
        liked.id,
        rated_skip.id,
    }

    now = datetime(2026, 1, 1, 12, 0, 0)
    explicit = replace(
        synthetic_records(1)[0],
        rated_at=now - timedelta(days=180),
        strength=2,
    )
    weak = replace(
        synthetic_records(2)[1],
        label=0,
        rated_at=now - timedelta(days=900),
        strength=2,
        sample_weight_override=0.35,
    )
    weights = compute_sample_weights([explicit, weak], half_life_days=180, now=now)
    assert weights is not None
    assert weights[0] == pytest.approx(1.0)  # 0.5 decay * 2 strength
    assert weights[1] == pytest.approx(0.35)  # override not overwritten

    only_weak = compute_sample_weights(
        [weak], half_life_days=0, now=now
    )
    assert only_weak is not None
    assert only_weak.tolist() == pytest.approx([0.35])


async def test_skip_endpoint_increments_atomically(
    auth_client: AsyncClient, app_session
) -> None:
    item = await create_item(app_session, "SKP-API-001")
    await app_session.commit()

    first = await auth_client.post(f"/api/v1/items/{item.id}/skip")
    assert first.status_code == 200, first.text
    assert first.json() == {"item_id": item.id, "skip_count": 1}

    second = await auth_client.post(f"/api/v1/items/{item.id}/skip")
    assert second.status_code == 200, second.text
    assert second.json() == {"item_id": item.id, "skip_count": 2}

    async with AsyncSessionLocal() as session:
        row = await session.scalar(
            select(ItemInteraction).where(
                ItemInteraction.item_id == item.id,
                ItemInteraction.interaction_type == "skip",
            )
        )
        assert row is not None
        assert row.count == 2

    missing = await auth_client.post("/api/v1/items/999999/skip")
    assert missing.status_code == 404


# ---------------------------------------------------------------------------
# 3.2 External multimodal embedding API
# ---------------------------------------------------------------------------
def test_extract_external_embedding_request_and_normalisation(tmp_path: Path) -> None:
    image_path = tmp_path / "cover.jpg"
    _write_cover(image_path)
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("authorization")
        captured["payload"] = json.loads(request.content.decode())
        return httpx.Response(
            200, json={"data": [{"embedding": [3.0, 4.0, 0.0]}]}
        )

    vector = extract_external_embedding(
        image_path,
        endpoint="https://embed.example.test/v1/embed",
        api_key="sk-test",
        model="vis-embed-1",
        transport=httpx.MockTransport(handler),
    )
    assert captured["url"] == "https://embed.example.test/v1/embed"
    assert captured["authorization"] == "Bearer sk-test"
    payload = captured["payload"]
    assert isinstance(payload, dict)
    assert payload["model"] == "vis-embed-1"
    data_uri = payload["input"][0]["image"]
    assert data_uri.startswith("data:image/jpeg;base64,")
    assert np.linalg.norm(vector) == pytest.approx(1.0, abs=1e-4)
    assert vector == pytest.approx([0.6, 0.8, 0.0], abs=1e-4)

    def top_level_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embedding": [0.0, 5.0]})

    top_level = extract_external_embedding(
        image_path,
        endpoint="https://embed.example.test/v1/embed",
        api_key=None,
        model=None,
        transport=httpx.MockTransport(top_level_handler),
    )
    assert top_level == pytest.approx([0.0, 1.0], abs=1e-4)

    def bad_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": True})

    with pytest.raises(ValueError):
        extract_external_embedding(
            image_path,
            endpoint="https://embed.example.test/v1/embed",
            api_key=None,
            model=None,
            transport=httpx.MockTransport(bad_handler),
        )


async def test_index_visual_embeddings_external_and_local_fallback(
    db_session, tmp_path: Path
) -> None:
    cover_dir = tmp_path / "covers"
    item_a = await create_item(db_session, "EMB-001")
    item_b = await create_item(db_session, "EMB-002")
    _write_cover(cover_dir / "EMB-001.jpg", (220, 20, 20))
    _write_cover(cover_dir / "EMB-002.jpg", (20, 20, 220))
    await db_session.commit()

    calls = {"count": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(200, json={"data": [{"embedding": [1.0, 0.0, 0.0]}]})
        return httpx.Response(500, json={"error": "boom"})

    summary = await index_visual_embeddings(
        db_session,
        cover_dir,
        embedding_endpoint="https://embed.example.test/v1/embed",
        embedding_model="vis-1",
        embedding_api_key="sk-test",
        transport=httpx.MockTransport(handler),
    )
    assert summary["processed"] == 2
    assert summary["failed"] == 0
    assert summary["external_enabled"] is True
    assert summary["external_indexed"] == 1
    assert summary["fallback_count"] == 1
    assert summary["provider"] == PROVIDER_EXTERNAL

    rows = {
        row.item_id: row
        for row in (await db_session.scalars(select(ItemEmbedding))).all()
    }
    assert rows[item_a.id].provider == PROVIDER_EXTERNAL
    assert rows[item_a.id].dim == 3
    assert json.loads(rows[item_a.id].vector_json) == pytest.approx([1.0, 0.0, 0.0])
    assert rows[item_b.id].provider == PROVIDER_LOCAL
    assert rows[item_b.id].dim == VISUAL_VECTOR_DIM
    assert len(json.loads(rows[item_b.id].vector_json)) == VISUAL_VECTOR_DIM


async def test_index_visual_embeddings_reads_app_settings(
    db_session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cover_dir = tmp_path / "covers"
    item = await create_item(db_session, "EMB-SET-001")
    _write_cover(cover_dir / "EMB-SET-001.jpg")
    await save_app_settings(
        db_session,
        {
            "ai.embedding_endpoint": "https://settings.example.test/embed",
            "ai.embedding_model": "settings-model",
            "ai.embedding_api_key": "sk-settings",
        },
    )
    captured: dict[str, object] = {}

    def fake_external(image_path, *, endpoint, api_key, model, timeout=30.0, transport=None):
        captured.update(
            endpoint=endpoint, api_key=api_key, model=model, path=Path(image_path)
        )
        return [0.0, 1.0, 0.0]

    monkeypatch.setattr(vision, "extract_external_embedding", fake_external)

    summary = await index_visual_embeddings(db_session, cover_dir)
    assert summary["external_enabled"] is True
    assert captured["endpoint"] == "https://settings.example.test/embed"
    assert captured["model"] == "settings-model"
    assert captured["api_key"] == "sk-settings"
    row = await db_session.scalar(
        select(ItemEmbedding).where(ItemEmbedding.item_id == item.id)
    )
    assert row is not None
    assert row.provider == PROVIDER_EXTERNAL
    assert row.dim == 3


async def test_visual_index_task_handler_uses_settings(
    app_session, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    item = await create_item(app_session, "EMB-JOB-001")
    await save_app_settings(
        app_session,
        {
            "ai.embedding_endpoint": "https://job.example.test/embed",
            "ai.embedding_model": "job-model",
            "ai.embedding_api_key": "",
            "ai.api_key": "sk-fallback",
        },
    )
    await app_session.commit()
    _write_cover(data_dir / "cache" / "covers" / f"{item.fanhao}.jpg")
    captured: dict[str, object] = {}

    def fake_external(image_path, *, endpoint, api_key, model, timeout=30.0, transport=None):
        captured.update(endpoint=endpoint, api_key=api_key, model=model)
        return [1.0, 0.0]

    monkeypatch.setattr(vision, "extract_external_embedding", fake_external)

    result = await handlers.visual_index_task_handler(FakeTaskContext(), {})
    assert result["external_enabled"] is True
    assert captured["endpoint"] == "https://job.example.test/embed"
    assert captured["model"] == "job-model"
    assert captured["api_key"] == "sk-fallback"

    async with AsyncSessionLocal() as session:
        row = await session.scalar(
            select(ItemEmbedding).where(ItemEmbedding.item_id == item.id)
        )
        assert row is not None
        assert row.provider == PROVIDER_EXTERNAL
        assert row.dim == 2


# ---------------------------------------------------------------------------
# 3.3 External metadata enrich-tags
# ---------------------------------------------------------------------------
async def test_enrich_external_tags_endpoint_is_idempotent(
    auth_client: AsyncClient, app_session
) -> None:
    item = await create_item(app_session, "ENR-001")
    unmatched = await create_item(app_session, "ENR-002")
    app_session.add_all(
        [
            ExternalActivity(
                platform="missav",
                activity_type="favorite",
                url="https://missav.com/dm1/enr-001",
                title="ENR-001",
                fanhao="ENR-001",
                matched_item_id=item.id,
                tags_json=json.dumps(["Chinese Subtitle", "uncensored"]),
            ),
            ExternalActivity(
                platform="missav",
                activity_type="watch",
                url="https://missav.com/dm2/enr-001",
                title="ENR-001",
                fanhao="ENR-001",
                matched_item_id=item.id,
                tags_json=json.dumps(["HD"]),
            ),
            ExternalActivity(
                platform="pornhub",
                activity_type="favorite",
                url="https://pornhub.com/view_video.php?viewkey=enr002",
                title="ENR-002",
                fanhao="ENR-002",
                matched_item_id=None,
                tags_json=json.dumps(["milf"]),
            ),
        ]
    )
    await app_session.commit()

    first = await auth_client.post("/api/v1/external/enrich-tags")
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["items_updated"] == 1
    assert body["tags_added"] == 6

    async with AsyncSessionLocal() as session:
        tags = list(
            (
                await session.scalars(
                    select(Tag).where(Tag.type_ == "external")
                )
            ).all()
        )
        assert {tag.value for tag in tags} == {
            "missav",
            "favorite",
            "chinese-subtitle",
            "uncensored",
            "watch",
            "hd",
        }
        links = await session.scalar(
            select(func.count()).select_from(ItemTag).where(ItemTag.item_id == item.id)
        )
        assert links == 6
        unmatched_links = await session.scalar(
            select(func.count())
            .select_from(ItemTag)
            .where(ItemTag.item_id == unmatched.id)
        )
        assert unmatched_links == 0

    second = await auth_client.post("/api/v1/external/enrich-tags")
    assert second.status_code == 200
    assert second.json() == {"items_updated": 0, "tags_added": 0}

    search = await auth_client.get(
        "/api/v1/items",
        params={"tag_type": "external", "tag_value": "chinese-subtitle"},
    )
    assert search.status_code == 200
    assert [entry["id"] for entry in search.json()["items"]] == [item.id]


# ---------------------------------------------------------------------------
# 3.1 Predictor backwards compatibility
# ---------------------------------------------------------------------------
def test_predict_batch_handles_old_and_new_pipeline_widths() -> None:
    from sklearn.linear_model import LogisticRegression

    records = synthetic_records(24)
    labels = np.asarray([record.label for record in records])

    old_pipeline = build_pipeline(LogisticRegression(max_iter=300))
    old_pipeline.fit(records_to_matrix(records), labels)
    with_visual = [
        replace(record, visual_vector=[0.5, 0.5, 0.0]) for record in records
    ]
    old_predictions = predict_batch(old_pipeline, with_visual)
    assert len(old_predictions) == 24
    assert all(0.0 <= prediction.score <= 1.0 for prediction in old_predictions)

    visual_records = _visual_records(24, dim=3)
    new_pipeline = build_pipeline(
        LogisticRegression(max_iter=300),
        visual_dim=3,
        use_visual=True,
    )
    new_pipeline.fit(
        records_to_matrix(visual_records, visual_dim=3),
        np.asarray([record.label for record in visual_records]),
    )
    missing_visual = [
        replace(record, visual_vector=None) for record in visual_records[:5]
    ]
    missing_visual.append(
        replace(visual_records[5], visual_vector=[0.1])  # padded to 3
    )
    new_predictions = predict_batch(new_pipeline, missing_visual)
    assert len(new_predictions) == 6
    assert all(0.0 <= prediction.score <= 1.0 for prediction in new_predictions)


async def test_train_handler_passes_track2_settings(
    app_session, monkeypatch: pytest.MonkeyPatch
) -> None:
    await save_app_settings(
        app_session,
        {
            "ml.use_visual_features": "false",
            "ml.use_external_tags": "false",
            "ml.use_skip_feedback": "true",
            "ml.skip_negative_threshold": "3",
            "ml.skip_negative_weight": "0.5",
        },
    )
    await app_session.commit()
    captured_load: dict[str, object] = {}
    captured_train: dict[str, object] = {}

    async def fake_load(session, **kwargs):
        captured_load.update(kwargs)
        return synthetic_records(72)

    def fake_run(records, **kwargs):
        captured_train.update(kwargs)
        return SimpleNamespace(
            version="vtest",
            as_dict=lambda: {"version": "vtest"},
        )

    async def fake_register(session, result):
        return SimpleNamespace(id=1, version="vtest")

    monkeypatch.setattr(handlers, "load_training_samples", fake_load)
    monkeypatch.setattr(handlers, "run_training", fake_run)
    monkeypatch.setattr(handlers, "register_model", fake_register)

    summary = await handlers.train_task_handler(
        FakeTaskContext(), {"auto_recompute": False}
    )
    assert summary["model_version_id"] == 1
    assert captured_load["include_skips"] is True
    assert captured_load["skip_threshold"] == 3
    assert captured_load["skip_weight"] == pytest.approx(0.5)
    assert captured_load["use_external_tags"] is False
    assert captured_train["use_visual_features"] is False


def test_build_feature_transformer_backwards_compatible_shape() -> None:
    from sklearn.linear_model import LogisticRegression

    records = synthetic_records(12)
    matrix = records_to_matrix(records)
    assert matrix.shape == (12, 4)
    pipeline = build_pipeline(LogisticRegression(max_iter=200))
    pipeline.fit(matrix, np.asarray([record.label for record in records]))
    names = extract_feature_names(pipeline)
    assert "length_minutes" in names
    assert "release_year" in names
    assert not any(name.startswith("visual:__dim_") for name in names)

    transformer = build_feature_transformer(visual_dim=2, use_visual=False)
    assert len(transformer.transformers) == 3
