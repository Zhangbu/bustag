"""Authentication request/response schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=6, max_length=256)


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    is_admin: bool
    created_at: datetime


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserRead


class MessageResponse(BaseModel):
    message: str


class HealthResponse(BaseModel):
    status: str
    version: str
    database: str


class ApiTokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)


class ApiTokenRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    token_prefix: str
    scopes: str
    last_used_at: datetime | None = None
    created_at: datetime
    revoked_at: datetime | None = None


class ApiTokenCreated(ApiTokenRead):
    token: str


class LoginAttemptRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ip: str
    username: str
    success: bool
    user_agent: str | None = None
    created_at: datetime
