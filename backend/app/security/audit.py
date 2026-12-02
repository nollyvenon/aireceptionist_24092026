"""Audit trail writes. An entry records what changed and by whom, never a secret's value."""

from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import AuditLog


async def record_audit(
    db: AsyncSession,
    *,
    request: Request,
    tenant_id: UUID,
    user_id: UUID,
    action: str,
    resource_type: str,
    resource_id: str,
    changes: dict,
) -> None:
    """Stage an audit entry in the current transaction. The caller commits it with the change."""
    db.add(
        AuditLog(
            tenant_id=tenant_id,
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            changes=changes,
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )
    )
