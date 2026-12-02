"""Timeline entries. Routers and services stage an activity in the caller's transaction and commit it with the change."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import Activity, ActivityKindEnum


def stage_activity(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    kind: str,
    subject: Optional[str] = None,
    body: Optional[str] = None,
    created_by: Optional[UUID] = None,
    contact_id: Optional[UUID] = None,
    company_id: Optional[UUID] = None,
    deal_id: Optional[UUID] = None,
) -> Activity:
    if kind not in (*ActivityKindEnum.MANUAL, ActivityKindEnum.SYSTEM):
        raise ValueError(f"unknown activity kind: {kind}")
    activity = Activity(
        tenant_id=tenant_id,
        kind=kind,
        subject=subject,
        body=body,
        created_by=created_by,
        contact_id=contact_id,
        company_id=company_id,
        deal_id=deal_id,
    )
    db.add(activity)
    return activity
