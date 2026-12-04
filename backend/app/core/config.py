"""Application configuration.

All settings are read lazily through :func:`get_settings`. Importing this module
never touches the filesystem, creates directories or exits the interpreter.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the Bustag backend.

    Values can be supplied through environment variables prefixed with
    ``BUSTAG_`` (for example ``BUSTAG_DATA_DIR`` or
    ``BUSTAG_ADMIN_PASSWORD``) or through a ``.env`` file.
    """

    model_config = SettingsConfigDict(
        env_prefix="BUSTAG_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "Bustag"
    app_version: str = "1.0.0"
    debug: bool = False
    log_level: str = "INFO"
    api_prefix: str = "/api/v1"

    # Storage
    data_dir: Path = Path("data")
    db_filename: str = "bus.db"
    database_url: str | None = None

    # Static frontend build (``frontend/dist``). When omitted, the directory is
    # resolved relative to the repository root; when missing, the API runs
    # standalone without SPA hosting.
    frontend_dist: Path | None = None

    # Authentication
    secret_key: str | None = None
    secret_key_filename: str = ".secret_key"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7
    cookie_name: str = "bustag_token"
    cookie_secure: bool = False
    cookie_samesite: str = "lax"

    # Bootstrap administrator. The password is only used when the user does
    # not exist yet; afterwards it is never applied again.
    admin_username: str = "admin"
    admin_password: str = Field(default="admin123", repr=False)

    # CORS (comma separated, e.g. "http://localhost:5173,http://localhost:8080")
    cors_origins: str = ""

    # Server sent events
    sse_heartbeat_seconds: int = 15

    @property
    def db_path(self) -> Path:
        return self.data_dir / self.db_filename

    @property
    def database_uri(self) -> str:
        """SQLAlchemy async URL for the configured SQLite database."""
        if self.database_url:
            return self.database_url
        return f"sqlite+aiosqlite:///{self.db_path.resolve().as_posix()}"

    @property
    def secret_key_path(self) -> Path:
        return self.data_dir / self.secret_key_filename

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def ensure_data_dir(self) -> Path:
        """Create the data directory if needed and return it."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return self.data_dir


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings instance (cached)."""
    return Settings()
