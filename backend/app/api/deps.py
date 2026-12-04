"""Shared API dependencies."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import TokenError, decode_access_token, extract_token
from app.models import User

DbSession = Annotated[AsyncSession, Depends(get_db)]
_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


async def get_current_user(request: Request, db: DbSession) -> User:
    """Resolve the current user from a Bearer token or the HttpOnly cookie."""
    token = extract_token(request)
    if not token:
        raise _UNAUTHORIZED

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
