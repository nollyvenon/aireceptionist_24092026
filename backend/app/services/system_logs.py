"""Persisted system log: writes operational events and serves the filtered viewer in the platform console."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import SystemLog
from app.services.platform_query import contains_pattern

LEVELS = ("info", "warning", "error")
MAX_MESSAGE_LENGTH = 2000


def add_system_log(
    db: AsyncSession,
    *,
    level: str,
    component: str,
    message: str,
    tenant_id: UUID | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Stage a system log row in the current transaction. The caller commits it."""
    if level not in LEVELS:
        raise ValueError(f"Unknown system log level: {level}")
    db.add(
        SystemLog(
            level=level,
            component=component,
            message=message[:MAX_MESSAGE_LENGTH],
            tenant_id=tenant_id,
            details=details or {},
        )
    )


async def query_system_logs(
    db: AsyncSession,
    *,
    level: str | None = None,
    component: str | None = None,
    tenant_id: UUID | None = None,
    text: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int,
    offset: int,
) -> tuple[list[SystemLog], int]:
    """Filter the system log. Every filter is optional and they combine. Newest entries come first."""
    conditions = []
    if level is not None:
        conditions.append(SystemLog.level == level)
    if component is not None:
        conditions.append(SystemLog.component == component)
    if tenant_id is not None:
        conditions.append(SystemLog.tenant_id == tenant_id)
    if text:
        conditions.append(SystemLog.message.ilike(contains_pattern(text), escape="\\"))
    if since is not None:
        conditions.append(SystemLog.created_at >= since)
    if until is not None:
        conditions.append(SystemLog.created_at < until)

    count_stmt = select(func.count()).select_from(SystemLog)
    page_stmt = select(SystemLog)
    for condition in conditions:
        count_stmt = count_stmt.where(condition)
        page_stmt = page_stmt.where(condition)

    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        await db.execute(
            page_stmt.order_by(SystemLog.created_at.desc(), SystemLog.id.desc()).limit(limit).offset(offset)
        )
    ).scalars().all()
    return list(rows), total
