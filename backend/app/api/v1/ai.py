"""AI taste reports, natural-language search and connectivity test endpoints."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query, Request, status
from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, DbSession
from app.api.v1.items import _apply_rate_status, _collect_items
from app.models import AIReport, Item, ItemRate, ItemTag, Tag
from app.schemas.ai import (
    AIReportListResponse,
    AIReportRead,
    AITestRequest,
    AITestResponse,
    NLSearchRequest,
    NLSearchResponse,
    ParsedSearchFilters,
    TasteReportRequest,
)
from app.schemas.auth import MessageResponse
from app.services.ai import (
    PROVIDER_LLM,
    PROVIDER_LOCAL,
    generate_taste_report,
    parse_nl_query_rules,
    parse_nl_search_with_llm,
    resolve_tag_hint,
    test_ai_connection,
)
from app.services.presenters import pagination
from app.services.settings import MASKED_VALUE, load_app_settings

router = APIRouter(prefix="/ai", tags=["ai"])


def _parse_context(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _report_to_read(report: AIReport) -> AIReportRead:
    return AIReportRead(
        id=report.id,
        report_type=report.report_type,
        provider=report.provider,
        model_name=report.model_name,
        title=report.title,
        content_markdown=report.content_markdown,
        context_summary_json=report.context_summary_json,
        context_summary=_parse_context(report.context_summary_json),
        created_at=report.created_at,
    )


@router.post("/taste-report", response_model=AIReportRead)
async def create_taste_report(
    request: Request,
    _user: CurrentUser,
    db: DbSession,
    payload: TasteReportRequest | None = Body(default=None),
) -> AIReportRead:
    """Generate a taste profile report, falling back to local statistics."""
    settings = await load_app_settings(db)
    transport = getattr(request.app.state, "http_transport", None)
    report = await generate_taste_report(
        db,
        settings,
        transport=transport,
        force_local=bool(payload.force_local) if payload is not None else False,
    )
    return _report_to_read(report)


@router.get("/reports", response_model=AIReportListResponse)
async def list_reports(
    _user: CurrentUser,
    db: DbSession,
    report_type: str | None = Query(default=None, max_length=32),
) -> AIReportListResponse:
    query = select(AIReport).order_by(AIReport.created_at.desc(), AIReport.id.desc())
    count_query = select(func.count(AIReport.id))
    if report_type:
        query = query.where(AIReport.report_type == report_type)
        count_query = count_query.where(AIReport.report_type == report_type)
    rows = list((await db.scalars(query)).all())
    total = int(await db.scalar(count_query) or 0)
    return AIReportListResponse(
        items=[_report_to_read(row) for row in rows],
        total=total,
    )


@router.delete("/reports/{report_id}", response_model=MessageResponse)
async def delete_report(
    report_id: int, _user: CurrentUser, db: DbSession
) -> MessageResponse:
    report = await db.get(AIReport, report_id)
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="AI report not found"
        )
    await db.delete(report)
    await db.commit()
    return MessageResponse(message="AI report deleted")


def _score_exists(min_score: float):
    return exists(
        select(ItemRate.id)
        .where(
            ItemRate.item_id == Item.id,
            ItemRate.score.is_not(None),
            ItemRate.score >= min_score,
        )
        .correlate(Item)
    )


def _parse_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


async def _execute_nl_search(
    session: AsyncSession,
    filters: ParsedSearchFilters,
    page: int,
    page_size: int,
) -> tuple[list[Item], int]:
    conditions = []
    if filters.q:
        pattern = f"%{filters.q.strip()}%"
        conditions.append(
            or_(Item.fanhao.ilike(pattern), Item.title.ilike(pattern))
        )
    if filters.tag_type or filters.tag_value:
        tag_query = (
            select(ItemTag.id)
            .join(Tag, Tag.id == ItemTag.tag_id)
            .where(ItemTag.item_id == Item.id)
        )
        if filters.tag_type:
            tag_query = tag_query.where(Tag.type_ == filters.tag_type)
        if filters.tag_value:
            tag_query = tag_query.where(Tag.value == filters.tag_value)
        conditions.append(exists(tag_query.correlate(Item)))
    date_from = _parse_date(filters.date_from)
    date_to = _parse_date(filters.date_to)
    if date_from is not None:
        conditions.append(Item.release_date >= date_from)
    if date_to is not None:
        conditions.append(Item.release_date <= date_to)
    if filters.min_length is not None:
        conditions.append(Item.length_minutes.is_not(None))
        conditions.append(Item.length_minutes >= filters.min_length)
    if filters.max_length is not None:
        conditions.append(Item.length_minutes.is_not(None))
        conditions.append(Item.length_minutes <= filters.max_length)
    if filters.min_score is not None:
        conditions.append(_score_exists(filters.min_score))

    count_query = select(func.count(Item.id)).select_from(Item)
    query = select(Item)
    for condition in conditions:
        count_query = count_query.where(condition)
        query = query.where(condition)

    query = _apply_rate_status(query, filters.rate_status)
    count_query = _apply_rate_status(count_query, filters.rate_status)
    total = int(await session.scalar(count_query) or 0)
    query = (
        query.order_by(Item.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = list((await session.scalars(query)).all())
    return items, total


@router.post("/nl-search", response_model=NLSearchResponse)
async def natural_language_search(
    payload: NLSearchRequest,
    request: Request,
    _user: CurrentUser,
    db: DbSession,
) -> NLSearchResponse:
    """Parse a natural-language query and execute a filtered item search."""
    settings = await load_app_settings(db)
    transport = getattr(request.app.state, "http_transport", None)
    provider = PROVIDER_LOCAL
    filters: dict[str, Any]

    api_base = (settings.get("ai.api_base") or "").strip()
    model = (settings.get("ai.model") or "").strip()
    if api_base and model:
        try:
            filters = await parse_nl_search_with_llm(
                payload.query, settings, transport=transport
            )
            provider = PROVIDER_LLM
        except Exception:  # noqa: BLE001 - fall back to deterministic parser
            filters = parse_nl_query_rules(payload.query)
            provider = PROVIDER_LOCAL
    else:
        filters = parse_nl_query_rules(payload.query)

    filters = await resolve_tag_hint(db, filters)
    parsed_filters = ParsedSearchFilters(**filters)
    items, total = await _execute_nl_search(
        db, parsed_filters, payload.page, payload.page_size
    )
    serialized = await _collect_items(db, items)
    return NLSearchResponse(
        query=payload.query,
        provider=provider,
        parsed_filters=parsed_filters,
        items=serialized,
        **pagination(total, payload.page, payload.page_size),
    )


@router.post("/test", response_model=AITestResponse)
async def test_ai(
    request: Request,
    _user: CurrentUser,
    db: DbSession,
    payload: AITestRequest | None = Body(default=None),
) -> AITestResponse:
    """Test connectivity of the configured OpenAI-compatible AI endpoint."""
    settings = dict(await load_app_settings(db))
    if payload is not None:
        if payload.api_base is not None:
            settings["ai.api_base"] = payload.api_base.strip()
        if payload.api_key is not None and payload.api_key != MASKED_VALUE:
            settings["ai.api_key"] = payload.api_key.strip()
        if payload.model is not None:
            settings["ai.model"] = payload.model.strip()
        if payload.timeout_seconds is not None:
            settings["ai.timeout_seconds"] = str(payload.timeout_seconds)
    transport = getattr(request.app.state, "http_transport", None)
    result = await test_ai_connection(settings, transport=transport)
    return AITestResponse(**result)


__all__ = ["router"]
