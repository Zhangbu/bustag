"""Model training, version management and recommendation jobs."""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select, update

from app.api.deps import CurrentUser, DbSession
from app.api.v1.tasks import get_task_manager
from app.ml import registry
from app.models import ModelVersion
from app.schemas.auth import MessageResponse
from app.schemas.ml import (
    ActiveModelResponse,
    MLJobResponse,
    ModelListResponse,
    ModelVersionRead,
    RecommendRequest,
    TrainRequest,
)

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


__all__ = ["model_to_read", "router"]
