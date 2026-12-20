"""APScheduler integration for periodic crawls and maintenance."""

from __future__ import annotations

from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.core.logging import get_logger
from app.services.maintenance import run_maintenance
from app.services.settings import as_bool, as_int, load_app_settings
from app.tasks.manager import TaskManager

logger = get_logger("tasks.scheduler")


class CrawlScheduler:
    """Schedules periodic crawl jobs according to ``app_settings``."""

    JOB_ID = "scheduled-crawl"
    MAINTENANCE_JOB_ID = "scheduled-maintenance"

    def __init__(self) -> None:
        self._scheduler = AsyncIOScheduler()
        self._app: Any | None = None
        self._started = False

    @property
    def scheduler(self) -> AsyncIOScheduler:
        return self._scheduler

    async def start(self, app: Any) -> None:
        """Start APScheduler and load the current schedule."""
        self._app = app
        if not self._scheduler.running:
            self._scheduler.start()
        self._started = True
        await self.reload()

    async def reload(self) -> None:
        """Re-read crawl and maintenance schedules dynamically."""
        if not self._scheduler.running:
            return
        async with AsyncSessionLocal() as session:
            settings = await load_app_settings(session)

        self._scheduler.remove_all_jobs()

        if as_bool(settings.get("crawl.enabled"), False):
            interval = max(60, as_int(settings.get("crawl.interval_seconds"), 10800))
            self._scheduler.add_job(
                self._trigger_crawl,
                trigger="interval",
                seconds=interval,
                id=self.JOB_ID,
                replace_existing=True,
                max_instances=1,
                coalesce=True,
            )
            logger.info("Scheduled crawl every %s seconds", interval)

        if as_bool(settings.get("maintenance.enabled"), True):
            interval_hours = max(
                1, as_int(settings.get("maintenance.interval_hours"), 24)
            )
            self._scheduler.add_job(
                self._trigger_maintenance,
                trigger="interval",
                seconds=max(60, interval_hours * 3600),
                id=self.MAINTENANCE_JOB_ID,
                replace_existing=True,
                max_instances=1,
                coalesce=True,
            )
            logger.info("Scheduled maintenance every %s hour(s)", interval_hours)

    async def _trigger_crawl(self) -> None:
        if self._app is None:
            return
        manager: TaskManager | None = getattr(self._app.state, "task_manager", None)
        if manager is None or not manager.running:
            logger.warning("Skipping scheduled crawl: task manager is not running")
            return

        async with AsyncSessionLocal() as session:
            settings = await load_app_settings(session)

        root_url = (settings.get("crawl.root_url") or "").strip()
        if not root_url:
            logger.warning("Skipping scheduled crawl: crawl.root_url is empty")
            return

        job_id = await manager.submit(
            "crawl",
            {
                "root_url": root_url,
                "start_page": 1,
                "max_count": as_int(settings.get("crawl.count"), 100),
                "stop_after_existing": as_int(settings.get("crawl.stop_after_existing"), 0),
            },
        )
        logger.info("Scheduled crawl queued as job %s", job_id)

    async def _trigger_maintenance(self) -> None:
        try:
            async with AsyncSessionLocal() as session:
                result = await run_maintenance(
                    session, get_settings().data_dir, vacuum=False
                )
            logger.info(
                "Scheduled maintenance finished: %s images removed, %s tasks deleted",
                result["pruned_images"]["removed"],
                result["deleted_tasks"],
            )
        except Exception:  # pragma: no cover - maintenance must not crash scheduler
            logger.warning("Scheduled maintenance failed", exc_info=True)

    def shutdown(self) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)
        self._started = False


__all__ = ["CrawlScheduler"]
