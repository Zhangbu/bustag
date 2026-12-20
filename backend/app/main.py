"""FastAPI application factory and lifespan wiring."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.database import AsyncSessionLocal, close_db, init_db
from app.core.logging import configure_logging, get_logger
from app.core.rate_limit import LoginRateLimiter
from app.core.security import hash_password
from app.crawler.image_cache import CoverCache
from app.models import User
from app.tasks.handlers import register_task_handlers
from app.tasks.manager import TaskManager
from app.tasks.scheduler import CrawlScheduler

logger = get_logger("main")


async def ensure_default_admin(settings: Settings | None = None) -> bool:
    """Create the bootstrap administrator if no user with that name exists.

    Returns ``True`` when a new user was created.
    """
    settings = settings or get_settings()
    async with AsyncSessionLocal() as session:
        existing = await session.scalar(select(User).where(User.username == settings.admin_username))
        if existing is not None:
            return False

        user = User(
            username=settings.admin_username,
            password_hash=hash_password(settings.admin_password),
            is_admin=True,
        )
        session.add(user)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            return False

    logger.warning(
        "Created default administrator %r. Change the password immediately%s.",
        settings.admin_username,
        " (using the default password)" if settings.admin_password == "admin123" else "",
    )
    return True


def resolve_frontend_dist(settings: Settings | None = None) -> Path | None:
    """Return the built SPA directory when it contains an ``index.html``."""
    settings = settings or get_settings()
    candidate = settings.frontend_dist
    if candidate is None:
        # backend/app/main.py -> repository root
        candidate = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    try:
        resolved = candidate.expanduser().resolve()
    except OSError:
        return None
    return resolved if (resolved / "index.html").is_file() else None


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI application (no I/O until the lifespan starts)."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(settings.log_level)
        logger.info("Starting %s %s", settings.app_name, settings.app_version)

        await init_db()
        await ensure_default_admin(settings)

        manager = TaskManager()
        app.state.task_manager = manager
        await manager.start()
        register_task_handlers(manager)

        app.state.cover_cache = CoverCache()
        app.state.http_transport = None

        scheduler = CrawlScheduler()
        app.state.scheduler = scheduler
        await scheduler.start(app)

        try:
            yield
        finally:
            scheduler.shutdown()
            await manager.stop()
            await close_db()
            logger.info("Application shutdown complete")

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
        debug=settings.debug,
    )
    app.state.login_rate_limiter = LoginRateLimiter()

    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    app.include_router(api_router, prefix=settings.api_prefix)

    # Optional SPA hosting: serve the Vite build and fall back to index.html so
    # BrowserRouter deep links work. Unknown /api/* paths stay JSON 404s.
    dist_dir = resolve_frontend_dist(settings)
    if dist_dir is not None:
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        index_file = dist_dir / "index.html"
        api_relative = settings.api_prefix.strip("/")

        @app.get("/{full_path:path}", include_in_schema=False, response_model=None)
        async def spa_fallback(full_path: str) -> FileResponse | JSONResponse:
            if full_path == api_relative or full_path.startswith(f"{api_relative}/"):
                return JSONResponse({"detail": "Not Found"}, status_code=404)

            if full_path:
                candidate: Path | None = (dist_dir / full_path).resolve()
                try:
                    candidate.relative_to(dist_dir)
                except ValueError:
                    candidate = None
                if candidate is not None and candidate.is_file():
                    return FileResponse(candidate)

            return FileResponse(index_file, headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
