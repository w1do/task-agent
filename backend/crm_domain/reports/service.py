from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from crm_core.context import AppContext
from crm_core.errors import ValidationError
from crm_core.models import utcnow
from crm_core.security import Principal
from crm_domain.common import iso, parse_datetime
from crm_domain.deals.models import Deal, DealStageHistory
from crm_domain.pipelines.models import Pipeline, Stage
from crm_domain.tasks.models import Task

BUCKETS = frozenset({"day", "week", "month"})
REPORT_FILTER_KEYS = frozenset({"pipeline_id", "owner", "date_from", "date_to"})


def _bound(raw: str | None, field: str, *, end: bool) -> datetime | None:
    if raw is None or not raw.strip():
        return None
    parsed = parse_datetime(raw, field)
    if parsed is None:
        return None
    if end and len(raw.strip()) <= 10:
        return parsed + timedelta(days=1) - timedelta(microseconds=1)
    return parsed


def _filters(
    statement: Any,
    *,
    pipeline_id: int | None,
    owner: str | None,
    date_from: datetime | None,
    date_to: datetime | None,
    column: Any,
) -> Any:
    if pipeline_id is not None:
        statement = statement.where(Deal.pipeline_id == pipeline_id)
    if owner:
        statement = statement.where(Deal.owner == owner)
    if date_from is not None:
        statement = statement.where(column >= date_from)
    if date_to is not None:
        statement = statement.where(column <= date_to)
    return statement


def _bucket_expression(session: AsyncSession, column: Any, bucket: str) -> Any:
    if bucket not in BUCKETS:
        raise ValidationError(
            "Недопустимый интервал группировки",
            details={"bucket": bucket, "available": sorted(BUCKETS)},
        )
    if session.get_bind().dialect.name == "postgresql":
        formats = {"day": "YYYY-MM-DD", "week": 'IYYY-"W"IW', "month": "YYYY-MM"}
        return func.to_char(column, formats[bucket])
    formats_sqlite = {"day": "%Y-%m-%d", "week": "%Y-W%W", "month": "%Y-%m"}
    return func.strftime(formats_sqlite[bucket], column)


async def _default_pipeline(session: AsyncSession, pipeline_id: int | None) -> Pipeline | None:
    if pipeline_id is not None:
        pipeline = await session.get(Pipeline, pipeline_id)
        if pipeline is None or pipeline.deleted_at is not None:
            raise ValidationError(
                f"Воронка {pipeline_id} не найдена",
                details={"pipeline_id": pipeline_id},
            )
        return pipeline
    return await session.scalar(
        select(Pipeline)
        .where(Pipeline.deleted_at.is_(None))
        .order_by(Pipeline.is_default.desc(), Pipeline.id)
        .limit(1),
    )


async def funnel_report(
    session: AsyncSession,
    _ctx: AppContext,
    _principal: Principal,
    *,
    pipeline_id: int | None = None,
    owner: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    from_datetime = _bound(date_from, "date_from", end=False)
    to_datetime = _bound(date_to, "date_to", end=True)
    pipeline = await _default_pipeline(session, pipeline_id)
    if pipeline is None:
        return {"pipeline_id": None, "stages": [], "conversion": [], "total": {"count": 0, "amount_minor": 0}}
    stages = list(
        (await session.scalars(
            select(Stage).where(Stage.pipeline_id == pipeline.id).order_by(Stage.order, Stage.id),
        )).all(),
    )
    deal_statement = _filters(
        select(
            Deal.stage_id,
            Deal.currency,
            func.count(Deal.id),
            func.coalesce(func.sum(Deal.amount_minor), 0),
        ).where(Deal.deleted_at.is_(None), Deal.pipeline_id == pipeline.id),
        pipeline_id=pipeline.id,
        owner=owner,
        date_from=from_datetime,
        date_to=to_datetime,
        column=Deal.created_at,
    ).group_by(Deal.stage_id, Deal.currency)
    deal_rows = (await session.execute(deal_statement)).all()
    by_stage: dict[int, dict[str, Any]] = {}
    total_amount = 0
    total_count = 0
    for deal_row in deal_rows:
        stage_id, currency, count, amount = deal_row[0], deal_row[1], deal_row[2], deal_row[3]
        entry = by_stage.setdefault(
            int(stage_id),
            {"count": 0, "amount_minor": 0, "currencies": {}},
        )
        entry["count"] = int(entry["count"]) + int(count)
        entry["amount_minor"] = int(entry["amount_minor"]) + int(amount)
        entry["currencies"][str(currency)] = {
            "count": int(count),
            "amount_minor": int(amount),
        }
        total_amount += int(amount)
        total_count += int(count)
    history_statements = select(
        DealStageHistory.from_stage_id,
        DealStageHistory.to_stage_id,
        func.count(func.distinct(DealStageHistory.deal_id)),
    ).where(DealStageHistory.pipeline_id == pipeline.id)
    if from_datetime is not None:
        history_statements = history_statements.where(DealStageHistory.changed_at >= from_datetime)
    if to_datetime is not None:
        history_statements = history_statements.where(DealStageHistory.changed_at <= to_datetime)
    history_grouped = history_statements.group_by(
        DealStageHistory.from_stage_id,
        DealStageHistory.to_stage_id,
    )
    transition_rows = (await session.execute(history_grouped)).all()
    transitions: dict[tuple[int | None, int | None], int] = {}
    for from_id, to_id, count in transition_rows:
        transitions[(from_id, to_id)] = int(count)
    duration_rows = (
        await session.execute(
            select(
                DealStageHistory.from_stage_id,
                func.coalesce(func.avg(DealStageHistory.duration_seconds), 0),
                func.count(DealStageHistory.id),
            )
            .where(DealStageHistory.pipeline_id == pipeline.id, DealStageHistory.from_stage_id.is_not(None))
            .group_by(DealStageHistory.from_stage_id),
        )
    ).all()
    durations: dict[int, tuple[float, int]] = {}
    for duration_row in duration_rows:
        stage_id, average, count = duration_row[0], duration_row[1], duration_row[2]
        if stage_id is not None:
            durations[int(stage_id)] = (float(average or 0), int(count))
    stage_payloads: list[dict[str, Any]] = []
    stage_ids = [stage.id for stage in stages]
    deals_in_stage: dict[int, int] = {}
    for stage in stages:
        stage_deals = by_stage.get(
            stage.id,
            {"count": 0, "amount_minor": 0, "currencies": {}},
        )
        duration = durations.get(stage.id, (0.0, 0))
        stage_payloads.append(
            {
                "stage_id": stage.id,
                "name": stage.name,
                "order": stage.order,
                "kind": stage.kind,
                "probability": stage.probability,
                "deal_count": stage_deals["count"],
                "amount_minor": stage_deals["amount_minor"],
                "currencies": stage_deals["currencies"],
                "avg_duration_seconds": round(duration[0], 2),
                "history_entries": duration[1],
            },
        )
        deals_in_stage[stage.id] = int(stage_deals["count"])
    conversion: list[dict[str, Any]] = []
    for index in range(len(stage_ids) - 1):
        current_stage = stage_ids[index]
        next_stage = stage_ids[index + 1]
        current_deal_rows = (
            await session.scalars(
                select(DealStageHistory.deal_id)
                .where(
                    DealStageHistory.pipeline_id == pipeline.id,
                    DealStageHistory.from_stage_id == current_stage,
                )
                .distinct(),
            )
        ).all()
        current_deals = {int(item) for item in current_deal_rows}
        current_active = (
            await session.scalars(
                select(Deal.id).where(
                    Deal.deleted_at.is_(None),
                    Deal.pipeline_id == pipeline.id,
                    Deal.stage_id == current_stage,
                ),
            )
        ).all()
        current_deals |= {int(item) for item in current_active}
        transitioned = transitions.get((current_stage, next_stage), 0)
        total = len(current_deals)
        conversion.append(
            {
                "from_stage_id": current_stage,
                "to_stage_id": next_stage,
                "from_stage_name": stages[index].name,
                "to_stage_name": stages[index + 1].name,
                "deals": transitioned,
                "total": total,
                "rate": round(transitioned / total, 4) if total else 0.0,
            },
        )
    return {
        "pipeline_id": pipeline.id,
        "pipeline_name": pipeline.name,
        "stages": stage_payloads,
        "conversion": conversion,
        "total": {"count": total_count, "amount_minor": total_amount},
        "period": {"from": iso(from_datetime), "to": iso(to_datetime)},
    }


async def conversion_report(
    session: AsyncSession,
    _ctx: AppContext,
    _principal: Principal,
    *,
    bucket: str = "month",
    pipeline_id: int | None = None,
    owner: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    from_datetime = _bound(date_from, "date_from", end=False)
    to_datetime = _bound(date_to, "date_to", end=True)
    created_bucket = _bucket_expression(session, Deal.created_at, bucket)
    created_statement = _filters(
        select(created_bucket, func.count(Deal.id)).where(Deal.deleted_at.is_(None)),
        pipeline_id=pipeline_id,
        owner=owner,
        date_from=from_datetime,
        date_to=to_datetime,
        column=Deal.created_at,
    ).group_by(created_bucket)
    created_rows = (await session.execute(created_statement)).all()
    created = {str(created_row[0]): int(created_row[1]) for created_row in created_rows}
    won_time = func.coalesce(Deal.won_at, Deal.closed_at, Deal.updated_at)
    won_bucket = _bucket_expression(session, won_time, bucket)
    won_statement = _filters(
        select(won_bucket, func.count(Deal.id)).where(
            Deal.deleted_at.is_(None),
            Deal.status == "won",
        ),
        pipeline_id=pipeline_id,
        owner=owner,
        date_from=from_datetime,
        date_to=to_datetime,
        column=won_time,
    ).group_by(won_bucket)
    won_rows = (await session.execute(won_statement)).all()
    won = {str(won_row[0]): int(won_row[1]) for won_row in won_rows}
    periods = sorted(set(created) | set(won))
    return {
        "bucket": bucket,
        "items": [
            {
                "period": period,
                "created": created.get(period, 0),
                "won": won.get(period, 0),
                "conversion": round(won.get(period, 0) / created[period], 4)
                if created.get(period)
                else 0.0,
            }
            for period in periods
        ],
        "total": {
            "created": sum(created.values()),
            "won": sum(won.values()),
            "conversion": round(sum(won.values()) / sum(created.values()), 4)
            if sum(created.values())
            else 0.0,
        },
        "period": {"from": iso(from_datetime), "to": iso(to_datetime)},
    }


async def revenue_report(
    session: AsyncSession,
    _ctx: AppContext,
    _principal: Principal,
    *,
    bucket: str = "month",
    pipeline_id: int | None = None,
    owner: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    from_datetime = _bound(date_from, "date_from", end=False)
    to_datetime = _bound(date_to, "date_to", end=True)
    won_time = func.coalesce(Deal.won_at, Deal.closed_at, Deal.updated_at)
    period_expression = _bucket_expression(session, won_time, bucket)
    statement = _filters(
        select(
            period_expression,
            Deal.currency,
            func.count(Deal.id),
            func.coalesce(func.sum(Deal.amount_minor), 0),
        ).where(Deal.deleted_at.is_(None), Deal.status == "won"),
        pipeline_id=pipeline_id,
        owner=owner,
        date_from=from_datetime,
        date_to=to_datetime,
        column=won_time,
    ).group_by(period_expression, Deal.currency)
    rows = (await session.execute(statement)).all()
    items: list[dict[str, Any]] = [
        {
            "period": str(revenue_row[0]),
            "currency": str(revenue_row[1]),
            "amount_minor": int(revenue_row[3]),
            "deals": int(revenue_row[2]),
        }
        for revenue_row in rows
    ]
    items.sort(key=lambda item: (item["period"], item["currency"]))
    totals: dict[str, dict[str, int]] = {}
    for item in items:
        bucket_total = totals.setdefault(item["currency"], {"amount_minor": 0, "deals": 0})
        bucket_total["amount_minor"] += item["amount_minor"]
        bucket_total["deals"] += item["deals"]
    return {
        "bucket": bucket,
        "items": items,
        "totals": [
            {
                "currency": currency,
                "amount_minor": values["amount_minor"],
                "deals": values["deals"],
            }
            for currency, values in sorted(totals.items())
        ],
        "period": {"from": iso(from_datetime), "to": iso(to_datetime)},
    }


async def managers_report(
    session: AsyncSession,
    _ctx: AppContext,
    _principal: Principal,
    *,
    pipeline_id: int | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    from_datetime = _bound(date_from, "date_from", end=False)
    to_datetime = _bound(date_to, "date_to", end=True)
    statement = _filters(
        select(
            Deal.owner,
            Deal.currency,
            Deal.status,
            func.count(Deal.id),
            func.coalesce(func.sum(Deal.amount_minor), 0),
        ).where(Deal.deleted_at.is_(None)),
        pipeline_id=pipeline_id,
        owner=None,
        date_from=from_datetime,
        date_to=to_datetime,
        column=Deal.created_at,
    ).group_by(Deal.owner, Deal.currency, Deal.status)
    rows = (await session.execute(statement)).all()
    managers: dict[str | None, dict[str, Any]] = {}
    for manager_row in rows:
        owner_value, currency, status, count_value, amount = (
            manager_row[0],
            manager_row[1],
            manager_row[2],
            manager_row[3],
            manager_row[4],
        )
        owner_key = str(owner_value) if owner_value is not None else None
        count = int(count_value)
        amount_minor = int(amount)
        entry = managers.setdefault(
            owner_key,
            {
                "owner": owner_key,
                "deals": 0,
                "won_deals": 0,
                "won_amount_minor": 0,
                "currencies": {},
            },
        )
        entry["deals"] = int(entry["deals"]) + count
        currencies: dict[str, dict[str, int]] = entry["currencies"]
        currency_entry = currencies.setdefault(
            str(currency),
            {"deals": 0, "amount_minor": 0, "won_deals": 0, "won_amount_minor": 0},
        )
        currency_entry["deals"] = int(currency_entry["deals"]) + count
        currency_entry["amount_minor"] = int(currency_entry["amount_minor"]) + amount_minor
        if status == "won":
            entry["won_deals"] = int(entry["won_deals"]) + count
            entry["won_amount_minor"] = int(entry["won_amount_minor"]) + amount_minor
            currency_entry["won_deals"] = int(currency_entry["won_deals"]) + count
            currency_entry["won_amount_minor"] = (
                int(currency_entry["won_amount_minor"]) + amount_minor
            )
    items = sorted(
        managers.values(),
        key=lambda item: (-int(item["won_amount_minor"]), str(item["owner"] or "")),
    )
    return {
        "items": items,
        "total": len(items),
        "period": {"from": iso(from_datetime), "to": iso(to_datetime)},
    }


async def overdue_tasks_report(
    session: AsyncSession,
    _ctx: AppContext,
    _principal: Principal,
    *,
    assignee: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    now = utcnow()
    condition = [
        Task.deleted_at.is_(None),
        Task.status == "open",
        Task.due_at.is_not(None),
        Task.due_at < now,
    ]
    if assignee:
        condition.append(Task.assignee == assignee)
    total = await session.scalar(select(func.count(Task.id)).where(*condition)) or 0
    grouped = (
        await session.execute(
            select(Task.assignee, func.count(Task.id)).where(*condition).group_by(Task.assignee),
        )
    ).all()
    rows = list(
        (await session.scalars(
            select(Task).where(*condition).order_by(Task.due_at.asc(), Task.id.asc()).limit(min(limit, 500)),
        )).all(),
    )
    return {
        "total": int(total),
        "by_assignee": [
            {"assignee": assignee_row[0], "count": int(assignee_row[1])}
            for assignee_row in sorted(
                grouped,
                key=lambda item: (-int(item[1]), str(item[0] or "")),
            )
        ],
        "items": [
            {
                "id": row.id,
                "title": row.title,
                "assignee": row.assignee,
                "due_at": iso(row.due_at),
                "contact_id": row.contact_id,
                "company_id": row.company_id,
                "deal_id": row.deal_id,
                "priority": row.priority,
            }
            for row in rows
        ],
        "generated_at": iso(now),
    }
