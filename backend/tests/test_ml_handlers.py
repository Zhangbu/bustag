"""Task-handler integration: post-crawl auto recommendation."""

from __future__ import annotations

from app.crawler.engine import CrawlSummary
from app.models import ItemRate, RateType
from app.services.settings import save_app_settings
from app.tasks import handlers
from app.tasks.handlers import crawl_task_handler
from helpers import FakeTaskContext, create_item, train_test_model
from sqlalchemy import select


class FakeCrawlerEngine:
    """No-network stand-in for AsyncCrawlerEngine."""

    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs

    async def __aenter__(self) -> FakeCrawlerEngine:
        return self

    async def __aexit__(self, *exc_info) -> bool:
        return False

    async def crawl(self, **kwargs) -> CrawlSummary:
        return CrawlSummary(items_processed=0)


async def test_crawl_triggers_auto_recommendation(
    app_session, monkeypatch
) -> None:
    await train_test_model(app_session)
    new_item = await create_item(app_session, "AUTO-001")
    await app_session.commit()

    monkeypatch.setattr(handlers, "AsyncCrawlerEngine", FakeCrawlerEngine)
    result = await crawl_task_handler(
        FakeTaskContext(), {"root_url": "https://example.test"}
    )

    assert result["recommendation"]["created"] == 1
    rate = await app_session.scalar(
        select(ItemRate).where(ItemRate.item_id == new_item.id)
    )
    assert rate is not None
    assert rate.rate_type == int(RateType.SYSTEM_RATE)


async def test_auto_recommendation_can_be_disabled(app_session, monkeypatch) -> None:
    await train_test_model(app_session)
    await save_app_settings(app_session, {"ml.auto_recommend_after_crawl": "false"})
    new_item = await create_item(app_session, "AUTO-002")
    await app_session.commit()

    monkeypatch.setattr(handlers, "AsyncCrawlerEngine", FakeCrawlerEngine)
    result = await crawl_task_handler(
        FakeTaskContext(), {"root_url": "https://example.test"}
    )

    assert "recommendation" not in result
    rate = await app_session.scalar(
        select(ItemRate).where(ItemRate.item_id == new_item.id)
    )
    assert rate is None
