"""Shared API dependencies."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import (
    API_TOKEN_PREFIX,
    TokenError,
    decode_access_token,
    extract_token,
    hash_api_token,
)
from app.models import ApiToken, User
from app.models.base import utcnow

DbSession = Annotated[AsyncSession, Depends(get_db)]
_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


async def get_current_user(request: Request, db: DbSession) -> User:
    """Resolve the current user from a personal API token, JWT or cookie."""
    token = extract_token(request)
    if not token:
        raise _UNAUTHORIZED

    if token.startswith(API_TOKEN_PREFIX):
        api_token = await db.scalar(
            select(ApiToken).where(
                ApiToken.token_hash == hash_api_token(token),
                ApiToken.revoked_at.is_(None),
            )
        )
        if api_token is None:
            raise _UNAUTHORIZED
        user = await db.get(User, api_token.user_id)
        if user is None:
            raise _UNAUTHORIZED
        api_token.last_used_at = utcnow()
        await db.commit()
        return user

    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except (TokenError, KeyError, TypeError, ValueError) as exc:
        raise _UNAUTHORIZED from exc

    user = await db.get(User, user_id)
    if user is None:
        raise _UNAUTHORIZED
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_optional_user(request: Request, db: DbSession) -> User | None:
    """Like :func:`get_current_user` but returns ``None`` for anonymous requests."""
    try:
        return await get_current_user(request, db)
    except HTTPException:
        return None
