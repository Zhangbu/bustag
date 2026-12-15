"""Model training, version management and recommendation jobs."""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, DbSession
from app.api.v1.tasks import get_task_manager
from app.ml import registry
from app.ml.predictor import load_active_model_version
from app.models import (
    ItemRate,
    ItemTag,
    ModelVersion,
    PreferenceRule,
    RateType,
    RateValue,
    Tag,
)
from app.models.base import utcnow
from app.schemas.auth import MessageResponse
from app.schemas.item import TagAggregate
from app.schemas.ml import (
    ActiveModelResponse,
    MLJobResponse,
    ModelListResponse,
    ModelVersionRead,
    OnboardingApplyRequest,
    OnboardingApplyResponse,
    OnboardingStatusResponse,
    RecommendRequest,
    TrainRequest,
)
from app.services.settings import as_int, load_app_settings

router = APIRouter(prefix="/ml", tags=["ml"])


def _parse_metrics(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def model_to_read(model: ModelVersion) -> ModelVersionRead:
    return ModelVersionRead(
        id=model.id,
        name=model.name,
        version=model.version,
        artifact_path=model.artifact_path,
        sample_count=model.sample_count,
        positive_count=model.positive_count,
        negative_count=model.negative_count,
        precision=model.precision,
        recall=model.recall,
        f1=model.f1,
        roc_auc=model.roc_auc,
        metrics_json=model.metrics_json,
        metrics=_parse_metrics(model.metrics_json),
        is_active=model.is_active,
        created_at=model.created_at,
    )


@router.get("/models", response_model=ModelListResponse)
async def list_models(_user: CurrentUser, db: DbSession) -> ModelListResponse:
    """List model versions newest first, including candidate comparison data."""
    models = list(
        (await db.scalars(select(ModelVersion).order_by(ModelVersion.id.desc()))).all()
    )
    active = next((model for model in models if model.is_active), None)
    return ModelListResponse(
        items=[model_to_read(model) for model in models],
        active_id=active.id if active is not None else None,
    )


@router.get("/models/active", response_model=ActiveModelResponse)
async def active_model(_user: CurrentUser, db: DbSession) -> ActiveModelResponse:
    """Return the currently active model, or ``null`` when none is trained."""
    model = await db.scalar(
        select(ModelVersion)
        .where(ModelVersion.is_active.is_(True))
        .order_by(ModelVersion.id.desc())
        .limit(1)
    )
    return ActiveModelResponse(active=model_to_read(model) if model is not None else None)


@router.post("/train", response_model=MLJobResponse)
async def start_training(
    payload: TrainRequest,
    request: Request,
    _user: CurrentUser,
) -> MLJobResponse:
    """Queue model training and return a task id immediately."""
    manager = get_task_manager(request)
    job_id = await manager.submit(
        "train", {"auto_recompute": payload.auto_recompute}
    )
    return MLJobResponse(job_id=job_id, job_type="train")


@router.post("/models/{version_id}/activate", response_model=ModelVersionRead)
async def activate_model(
    version_id: int,
    _user: CurrentUser,
    db: DbSession,
) -> ModelVersionRead:
    """Activate (or roll back to) a historical model version."""
    model = await db.get(ModelVersion, version_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Model version not found"
        )

    await db.execute(update(ModelVersion).values(is_active=False))
    model.is_active = True
    await db.commit()
    await db.refresh(model)
    return model_to_read(model)


@router.post("/recommend", response_model=MLJobResponse)
async def start_recommendation(
    payload: RecommendRequest,
    request: Request,
    _user: CurrentUser,
) -> MLJobResponse:
    """Queue a recommendation rebuild for unrated items."""
    manager = get_task_manager(request)
    job_id = await manager.submit(
        "recommend", {"recompute_existing": payload.recompute_existing}
    )
    return MLJobResponse(job_id=job_id, job_type="recommend")


@router.post("/visual-index", response_model=MLJobResponse)
async def start_visual_index(
    request: Request,
    _user: CurrentUser,
) -> MLJobResponse:
    """Queue background extraction of cached-cover visual vectors."""
    manager = get_task_manager(request)
    job_id = await manager.submit("visual_index", {})
    return MLJobResponse(job_id=job_id, job_type="visual_index")


@router.delete("/models/{version_id}", response_model=MessageResponse)
async def delete_model(
    version_id: int,
    _user: CurrentUser,
    db: DbSession,
) -> MessageResponse:
    """Delete an inactive model version and its artifact."""
    model = await db.get(ModelVersion, version_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Model version not found"
        )
    if model.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete the active model version",
        )

    artifact = model.artifact_path
    await db.delete(model)
    await db.commit()
    registry.delete_model(artifact)
    return MessageResponse(message="Model version deleted")


def _clean_values(values: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in values:
        value = str(raw).strip()
        if not value or value in seen:
            continue
        seen.add(value)
        cleaned.append(value)
    return cleaned


async def _top_tags(
    db: AsyncSession,
    tag_type: str,
    limit: int,
) -> list[TagAggregate]:
    rows = (
        await db.execute(
            select(
                Tag.type_.label("tag_type"),
                Tag.value.label("value"),
                Tag.url.label("url"),
                func.count(ItemTag.id).label("count"),
            )
            .join(ItemTag, ItemTag.tag_id == Tag.id)
            .where(Tag.type_ == tag_type)
            .group_by(Tag.id)
            .order_by(func.count(ItemTag.id).desc(), Tag.value.asc())
            .limit(limit)
        )
    ).all()
    return [
        TagAggregate(type=row.tag_type, value=row.value, url=row.url, count=row.count)
        for row in rows
    ]


async def _ensure_rule(
    db: AsyncSession,
    rule_type: str,
    target_type: str,
    target_value: str,
) -> bool:
    """Create a preference rule if missing. Returns ``True`` when created."""
    rule = await db.scalar(
        select(PreferenceRule).where(
            PreferenceRule.rule_type == rule_type,
            PreferenceRule.target_type == target_type,
            PreferenceRule.target_value == target_value,
        )
    )
    if rule is None:
        db.add(
            PreferenceRule(
                rule_type=rule_type,
                target_type=target_type,
                target_value=target_value,
                enabled=True,
            )
        )
        return True
    if not rule.enabled:
        rule.enabled = True
    return False


async def _seed_whitelist_recommendations(
    db: AsyncSession,
    whitelist: list[tuple[str, str]],
) -> int:
    """Seed rule-based system recommendations without touching user ratings."""
    feature_by_item: dict[int, set[str]] = {}
    for target_type, target_value in whitelist:
        item_ids = (
            await db.scalars(
                select(ItemTag.item_id)
                .join(Tag, Tag.id == ItemTag.tag_id)
                .where(
                    Tag.type_ == target_type,
                    Tag.value == target_value,
                )
            )
        ).all()
        feature = f"rule:whitelist:{target_type}:{target_value}"
        for item_id in item_ids:
            feature_by_item.setdefault(item_id, set()).add(feature)

    if not feature_by_item:
        return 0

    existing = {
        rate.item_id: rate
        for rate in (
            await db.scalars(
                select(ItemRate).where(ItemRate.item_id.in_(feature_by_item))
            )
        ).all()
    }

    seeded = 0
    now = utcnow()
    for item_id, features in sorted(feature_by_item.items()):
        rate = existing.get(item_id)
        if rate is not None and rate.rate_type == int(RateType.USER_RATE):
            continue  # never overwrite a user's own label

        explain_json = json.dumps(
            [{"feature": feature, "weight": 1.0} for feature in sorted(features)],
            ensure_ascii=False,
        )
        if rate is None:
            db.add(
                ItemRate(
                    item_id=item_id,
                    rate_type=int(RateType.SYSTEM_RATE),
                    rate_value=int(RateValue.LIKE),
                    score=0.95,
                    explain_json=explain_json,
                    model_version_id=None,
                    rated_at=now,
                )
            )
            seeded += 1
            continue

        already_seeded = (
            rate.rate_type == int(RateType.SYSTEM_RATE)
            and rate.rate_value == int(RateValue.LIKE)
            and rate.score == 0.95
            and rate.explain_json == explain_json
        )
        if already_seeded:
            continue

        rate.rate_type = int(RateType.SYSTEM_RATE)
        rate.rate_value = int(RateValue.LIKE)
        rate.score = 0.95
        rate.explain_json = explain_json
        rate.model_version_id = None
        rate.rated_at = now
        seeded += 1

    return seeded


@router.get("/onboarding/status", response_model=OnboardingStatusResponse)
async def onboarding_status(
    _user: CurrentUser,
    db: DbSession,
) -> OnboardingStatusResponse:
    """Return cold-start state plus popular stars and genres."""
    settings = await load_app_settings(db)
    min_train_samples = as_int(settings.get("ml.min_train_samples"), 50)
    user_rated_count = int(
        await db.scalar(
            select(func.count())
            .select_from(ItemRate)
            .where(ItemRate.rate_type == int(RateType.USER_RATE))
        )
        or 0
    )
    active = await load_active_model_version(db)
    has_active_model = active is not None

    return OnboardingStatusResponse(
        user_rated_count=user_rated_count,
        min_train_samples=min_train_samples,
        has_active_model=has_active_model,
        needs_onboarding=(
            not has_active_model and user_rated_count < min_train_samples
        ),
        top_stars=await _top_tags(db, "star", 15),
        top_genres=await _top_tags(db, "genre", 20),
    )


@router.post("/onboarding/apply", response_model=OnboardingApplyResponse)
async def onboarding_apply(
    payload: OnboardingApplyRequest,
    _user: CurrentUser,
    db: DbSession,
) -> OnboardingApplyResponse:
    """Persist onboarding preferences and optionally seed recommendations."""
    liked_stars = _clean_values(payload.liked_stars)
    liked_genres = _clean_values(payload.liked_genres)
    disliked_genres = _clean_values(payload.disliked_genres)

    rules_created = 0
    for value in liked_stars:
        rules_created += int(
            await _ensure_rule(db, "whitelist", "star", value)
        )
    for value in liked_genres:
        rules_created += int(
            await _ensure_rule(db, "whitelist", "genre", value)
        )
    for value in disliked_genres:
        rules_created += int(
            await _ensure_rule(db, "blacklist", "genre", value)
        )

    seeded = 0
    if payload.seed_recommendations and (liked_stars or liked_genres):
        whitelist = [
            *[("star", value) for value in liked_stars],
            *[("genre", value) for value in liked_genres],
        ]
        seeded = await _seed_whitelist_recommendations(db, whitelist)

    await db.commit()
    return OnboardingApplyResponse(
        rules_created=rules_created,
        seeded_recommendations=seeded,
    )


__all__ = ["model_to_read", "router"]
