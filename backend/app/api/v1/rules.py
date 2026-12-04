"""Preference whitelist / blacklist rule CRUD."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, DbSession
from app.models import PreferenceRule
from app.schemas.auth import MessageResponse
from app.schemas.rule import RuleCreate, RuleRead, RuleUpdate

router = APIRouter(prefix="/rules", tags=["rules"])


@router.get("", response_model=list[RuleRead])
async def list_rules(
    _user: CurrentUser,
    db: DbSession,
    rule_type: str | None = Query(default=None, pattern="^(whitelist|blacklist)$"),
    target_type: str | None = Query(default=None),
    enabled: bool | None = Query(default=None),
) -> list[RuleRead]:
    query = select(PreferenceRule).order_by(PreferenceRule.id.asc())
    if rule_type:
        query = query.where(PreferenceRule.rule_type == rule_type)
    if target_type:
        query = query.where(PreferenceRule.target_type == target_type)
    if enabled is not None:
        query = query.where(PreferenceRule.enabled.is_(enabled))
    rows = (await db.scalars(query)).all()
    return [RuleRead.model_validate(row) for row in rows]


@router.post("", response_model=RuleRead, status_code=status.HTTP_201_CREATED)
async def create_rule(payload: RuleCreate, _user: CurrentUser, db: DbSession) -> RuleRead:
    rule = PreferenceRule(
        rule_type=payload.rule_type,
        target_type=payload.target_type,
        target_value=payload.target_value.strip(),
        enabled=payload.enabled,
    )
    db.add(rule)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Rule already exists",
        ) from exc
    await db.refresh(rule)
    return RuleRead.model_validate(rule)


@router.patch("/{rule_id}", response_model=RuleRead)
async def update_rule(
    rule_id: int,
    payload: RuleUpdate,
    _user: CurrentUser,
    db: DbSession,
) -> RuleRead:
    rule = await db.get(PreferenceRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")

    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if field == "target_value" and isinstance(value, str):
            value = value.strip()
        setattr(rule, field, value)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Another rule with the same target already exists",
        ) from exc
    await db.refresh(rule)
    return RuleRead.model_validate(rule)


@router.delete("/{rule_id}", response_model=MessageResponse)
async def delete_rule(rule_id: int, _user: CurrentUser, db: DbSession) -> MessageResponse:
    rule = await db.get(PreferenceRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")
    await db.delete(rule)
    await db.commit()
    return MessageResponse(message="Rule deleted")
