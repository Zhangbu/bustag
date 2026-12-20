"""Authentication endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
from app.core.rate_limit import get_client_ip, get_login_rate_limiter
from app.core.security import (
    create_access_token,
    generate_api_token,
    hash_password,
    password_needs_rehash,
    verify_password,
)
from app.models import ApiToken, LoginAttempt, User
from app.models.base import utcnow
from app.schemas.auth import (
    ApiTokenCreate,
    ApiTokenCreated,
    ApiTokenRead,
    ChangePasswordRequest,
    LoginAttemptRead,
    LoginRequest,
    LoginResponse,
    MessageResponse,
    UserRead,
)

router = APIRouter(prefix="/auth", tags=["auth"])

_INVALID_CREDENTIALS = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Incorrect username or password",
    headers={"WWW-Authenticate": "Bearer"},
)


def _set_auth_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        max_age=settings.access_token_expire_minutes * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,  # type: ignore[arg-type]
        path="/",
    )


def _user_agent(request: Request) -> str | None:
    value = (request.headers.get("user-agent") or "").strip()
    return value[:255] if value else None


@router.post("/login", response_model=LoginResponse)
async def login(
    payload: LoginRequest,
    response: Response,
    request: Request,
    db: DbSession,
) -> LoginResponse:
    """Authenticate a user and set the HttpOnly auth cookie."""
    ip = get_client_ip(request)
    user_agent = _user_agent(request)
    limiter = get_login_rate_limiter(request)

    retry_after = limiter.retry_after(ip)
    if retry_after > 0:
        db.add(
            LoginAttempt(
                ip=ip,
                username=payload.username[:64],
                success=False,
                user_agent=user_agent,
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    user = await db.scalar(select(User).where(User.username == payload.username))
    if user is None or not verify_password(payload.password, user.password_hash):
        limiter.record_failure(ip)
        db.add(
            LoginAttempt(
                ip=ip,
                username=payload.username[:64],
                success=False,
                user_agent=user_agent,
            )
        )
        await db.commit()
        raise _INVALID_CREDENTIALS

    limiter.reset(ip)
    db.add(
        LoginAttempt(
            ip=ip,
            username=payload.username[:64],
            success=True,
            user_agent=user_agent,
        )
    )

    # Transparently upgrade migrated SHA-256 hashes to Argon2 on successful login.
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
    await db.commit()
    await db.refresh(user)

    settings = get_settings()
    token = create_access_token(user.id)
    _set_auth_cookie(response, token)
    return LoginResponse(
        access_token=token,
        expires_in=settings.access_token_expire_minutes * 60,
        user=UserRead.model_validate(user),
    )


@router.post("/logout", response_model=MessageResponse)
async def logout(response: Response) -> MessageResponse:
    """Clear the authentication cookie."""
    settings = get_settings()
    response.delete_cookie(key=settings.cookie_name, path="/")
    return MessageResponse(message="Logged out")


@router.get("/me", response_model=UserRead)
async def me(current_user: CurrentUser) -> UserRead:
    """Return the currently authenticated user."""
    return UserRead.model_validate(current_user)


@router.post("/change-password", response_model=MessageResponse)
async def change_password(
    payload: ChangePasswordRequest,
    current_user: CurrentUser,
    db: DbSession,
) -> MessageResponse:
    """Change the current user's password after verifying the old one."""
    if not verify_password(payload.old_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )
    if payload.old_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from the current password",
        )

    current_user.password_hash = hash_password(payload.new_password)
    await db.commit()
    return MessageResponse(message="Password changed successfully")


# ---------------------------------------------------------------------------
# Personal API tokens
# ---------------------------------------------------------------------------
@router.get("/tokens", response_model=list[ApiTokenRead])
async def list_api_tokens(current_user: CurrentUser, db: DbSession) -> list[ApiTokenRead]:
    """List the current user's active personal API tokens (never plaintext)."""
    rows = (
        await db.scalars(
            select(ApiToken)
            .where(
                ApiToken.user_id == current_user.id,
                ApiToken.revoked_at.is_(None),
            )
            .order_by(ApiToken.created_at.desc(), ApiToken.id.desc())
        )
    ).all()
    return [ApiTokenRead.model_validate(row) for row in rows]


@router.post(
    "/tokens",
    response_model=ApiTokenCreated,
    status_code=status.HTTP_201_CREATED,
)
async def create_api_token(
    payload: ApiTokenCreate,
    current_user: CurrentUser,
    db: DbSession,
) -> ApiTokenCreated:
    """Create a personal API token; the plaintext is returned exactly once."""
    raw_token, prefix, token_hash = generate_api_token()
    row = ApiToken(
        user_id=current_user.id,
        name=payload.name.strip(),
        token_prefix=prefix,
        token_hash=token_hash,
        scopes="external:write,read",
        created_at=utcnow(),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return ApiTokenCreated(
        **ApiTokenRead.model_validate(row).model_dump(),
        token=raw_token,
    )


@router.delete("/tokens/{token_id}", response_model=MessageResponse)
async def revoke_api_token(
    token_id: int,
    current_user: CurrentUser,
    db: DbSession,
) -> MessageResponse:
    """Revoke (soft-delete) one of the current user's API tokens."""
    row = await db.scalar(
        select(ApiToken).where(
            ApiToken.id == token_id,
            ApiToken.user_id == current_user.id,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API token not found",
        )
    if row.revoked_at is None:
        row.revoked_at = utcnow()
        await db.commit()
    return MessageResponse(message="API token revoked")


# ---------------------------------------------------------------------------
# Login audit trail
# ---------------------------------------------------------------------------
@router.get("/login-history", response_model=list[LoginAttemptRead])
async def login_history(
    current_user: CurrentUser,
    db: DbSession,
    limit: int = 30,
) -> list[LoginAttemptRead]:
    """Return recent login attempts, newest first."""
    del current_user  # authenticated access only
    bounded = max(1, min(int(limit), 200))
    rows = (
        await db.scalars(
            select(LoginAttempt)
            .order_by(LoginAttempt.created_at.desc(), LoginAttempt.id.desc())
            .limit(bounded)
        )
    ).all()
    return [LoginAttemptRead.model_validate(row) for row in rows]
