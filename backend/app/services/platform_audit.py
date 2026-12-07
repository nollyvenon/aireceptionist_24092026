"""Platform audit trail. Every state-changing platform action writes one row, in the same transaction as the change.

The changes column holds field-level before and after values for the fields that moved. It never holds a
secret, a password, a token or a provider credential.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import PlatformAuditLog, User


def record_platform_action(
    db: AsyncSession,
    *,
    request: Request | None,
    actor_user_id: UUID | None,
    action: str,
    target_type: str,
    target_id: str,
    changes: dict[str, Any],
    tenant_id: UUID | None = None,
) -> None:
    """Stage a platform audit row. The caller commits it with the change. A CLI action has no request."""
    client = request.client if request is not None else None
    db.add(
        PlatformAuditLog(
            actor_user_id=actor_user_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            tenant_id=tenant_id,
            changes=changes,
            ip_address=client.host if client is not None else None,
            user_agent=request.headers.get("user-agent") if request is not None else None,
        )
    )


def changed_fields(before: dict[str, Any], after: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Only the keys whose value moved, as {key: {"from": old, "to": new}}.

    A key that appears or disappears counts as moved, even when its value is None.
    """
    keys = dict.fromkeys([*before, *after])
    return {
        key: {"from": before.get(key), "to": after.get(key)}
        for key in keys
        if key not in before or key not in after or before[key] != after[key]
    }


async def query_platform_audit(
    db: AsyncSession,
    *,
    action: str | None = None,
    tenant_id: UUID | None = None,
    actor_user_id: UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int,
    offset: int,
) -> tuple[list[tuple[PlatformAuditLog, str | None]], int]:
    """Filter the platform audit trail. Each row comes with its actor's email, when there is an actor."""
    conditions = []
    if action is not None:
        conditions.append(PlatformAuditLog.action == action)
    if tenant_id is not None:
        conditions.append(PlatformAuditLog.tenant_id == tenant_id)
    if actor_user_id is not None:
        conditions.append(PlatformAuditLog.actor_user_id == actor_user_id)
    if since is not None:
        conditions.append(PlatformAuditLog.created_at >= since)
    if until is not None:
        conditions.append(PlatformAuditLog.created_at < until)

    count_stmt = select(func.count()).select_from(PlatformAuditLog)
    page_stmt = select(PlatformAuditLog, User.email).outerjoin(
        User, User.id == PlatformAuditLog.actor_user_id
    )
    for condition in conditions:
        count_stmt = count_stmt.where(condition)
        page_stmt = page_stmt.where(condition)

    total = (await db.execute(count_stmt)).scalar_one()
    result = await db.execute(
        page_stmt.order_by(PlatformAuditLog.created_at.desc(), PlatformAuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [(row[0], row[1]) for row in result.all()], total
