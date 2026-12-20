"""Password hashing and JWT authentication helpers.

Passwords are stored with Argon2 (``argon2-cffi``). The verifier also accepts
the legacy SHA-256 hashes produced by the v0.3 Bottle application so migrated
accounts can log in once and be transparently re-hashed.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Request

from app.core.config import get_settings

_PASSWORD_HASHER = PasswordHasher()
_LEGACY_SHA256_PREFIX = "sha256$"
_SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")
API_TOKEN_PREFIX = "bst_"
API_TOKEN_PREFIX_LENGTH = 12


class TokenError(Exception):
    """Raised when a JWT is missing, invalid or expired."""


# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------
def hash_password(password: str) -> str:
    """Hash a plaintext password with Argon2id."""
    return _PASSWORD_HASHER.hash(password)


def _verify_legacy_sha256(password: str, stored_hash: str) -> bool:
    digest = hashlib.sha256(password.encode("utf-8")).hexdigest()
    return hmac.compare_digest(digest, stored_hash.lower())


def is_legacy_password_hash(stored_hash: str) -> bool:
    """Return True when *stored_hash* is an un-migrated legacy SHA-256 hash."""
    if stored_hash.startswith(_LEGACY_SHA256_PREFIX):
        return True
    return bool(_SHA256_HEX_RE.fullmatch(stored_hash))


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against an Argon2 or legacy SHA-256 hash."""
    if not stored_hash:
        return False
    if stored_hash.startswith("$argon2"):
        try:
            return _PASSWORD_HASHER.verify(stored_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False
    if stored_hash.startswith(_LEGACY_SHA256_PREFIX):
        return _verify_legacy_sha256(password, stored_hash[len(_LEGACY_SHA256_PREFIX) :])
    if _SHA256_HEX_RE.fullmatch(stored_hash):
        return _verify_legacy_sha256(password, stored_hash)
    return False


def password_needs_rehash(stored_hash: str) -> bool:
    """Whether the stored hash should be upgraded to the current Argon2 params."""
    if is_legacy_password_hash(stored_hash):
        return True
    if stored_hash.startswith("$argon2"):
        try:
            return _PASSWORD_HASHER.check_needs_rehash(stored_hash)
        except InvalidHashError:
            return True
    return True


# ---------------------------------------------------------------------------
# Personal API tokens
# ---------------------------------------------------------------------------
def hash_api_token(raw: str) -> str:
    """Return the SHA-256 hex digest stored for a personal API token."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_api_token() -> tuple[str, str, str]:
    """Generate ``(raw_token, token_prefix, token_hash)`` for a personal token."""
    raw_token = f"{API_TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
    prefix = raw_token[:API_TOKEN_PREFIX_LENGTH]
    return raw_token, prefix, hash_api_token(raw_token)


# ---------------------------------------------------------------------------
# JWT
# ---------------------------------------------------------------------------
def _load_or_create_secret_key() -> str:
    """Return the configured JWT secret, persisting a random one if needed."""
    settings = get_settings()
    if settings.secret_key:
        return settings.secret_key

    path = Path(settings.secret_key_path)
    try:
        value = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        value = ""
    if value:
        return value

    settings.ensure_data_dir()
    value = secrets.token_urlsafe(48)
    try:
        # Create with 0600 permissions from the start, avoiding a world-readable window.
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        # Another process won the race; use its key.
        existing = path.read_text(encoding="utf-8").strip()
        if existing:
            return existing
        # Repair a pre-existing empty key file.
        path.write_text(value, encoding="utf-8")
        os.chmod(path, 0o600)
        return value
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(value)
    return value


def create_access_token(
    subject: str | int,
    *,
    expires_delta: timedelta | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    """Issue a signed access token for *subject* (usually the user id)."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))
    payload: dict[str, Any] = {
        "sub": str(subject),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "type": "access",
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, _load_or_create_secret_key(), algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate an access token, raising :class:`TokenError` on failure."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            _load_or_create_secret_key(),
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub"]},
            # Tolerate small wall-clock skew (e.g. WSL/NTP adjustments) so a
            # freshly issued token is not rejected as "not yet valid".
            leeway=timedelta(seconds=30),
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("Invalid token") from exc

    if payload.get("type") != "access":
        raise TokenError("Invalid token type")
    return payload


def extract_token(request: Request) -> str | None:
    """Extract the token from an ``Authorization`` header or the auth cookie."""
    settings = get_settings()
    authorization = request.headers.get("Authorization", "")
    if authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if token:
            return token
    cookie_token = request.cookies.get(settings.cookie_name)
    return cookie_token or None


__all__ = [
    "API_TOKEN_PREFIX",
    "TokenError",
    "create_access_token",
    "decode_access_token",
    "extract_token",
    "generate_api_token",
    "hash_api_token",
    "hash_password",
    "is_legacy_password_hash",
    "password_needs_rehash",
    "verify_password",
]
