"""Machine-learning API schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.item import TagAggregate


class ModelVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    version: str
    artifact_path: str | None = None
    sample_count: int
    positive_count: int
    negative_count: int
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    roc_auc: float | None = None
    metrics_json: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    is_active: bool
    created_at: datetime


class ModelListResponse(BaseModel):
    items: list[ModelVersionRead] = Field(default_factory=list)
    active_id: int | None = None


class ActiveModelResponse(BaseModel):
    active: ModelVersionRead | None = None


class TrainRequest(BaseModel):
    auto_recompute: bool = True


class RecommendRequest(BaseModel):
    recompute_existing: bool = False


class MLJobResponse(BaseModel):
    job_id: int
    job_type: str
    status: str = "pending"


class OnboardingStatusResponse(BaseModel):
    user_rated_count: int
    min_train_samples: int
    has_active_model: bool
    needs_onboarding: bool
    top_stars: list[TagAggregate] = Field(default_factory=list)
    top_genres: list[TagAggregate] = Field(default_factory=list)


class OnboardingApplyRequest(BaseModel):
    liked_stars: list[str] = Field(default_factory=list, max_length=500)
    liked_genres: list[str] = Field(default_factory=list, max_length=500)
    disliked_genres: list[str] = Field(default_factory=list, max_length=500)
    seed_recommendations: bool = True


class OnboardingApplyResponse(BaseModel):
    rules_created: int
    seeded_recommendations: int
