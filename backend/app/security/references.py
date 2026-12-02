"""Tenant-scoped checks for foreign keys supplied in request bodies."""

from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

REFERENCE_NOT_FOUND_DETAIL = "Referenced record was not found in this workspace"


async def ensure_reference(
    db: AsyncSession,
    model: type,
    record_id: Optional[UUID],
    tenant_id: UUID,
) -> None:
    """Raise 422 unless the referenced record exists in the caller's tenant.

    A missing record and a record owned by another tenant get the same response,
    so the API does not reveal which IDs exist in other workspaces.
    """
    if record_id is None:
        return
    result = await db.execute(
        select(model.id).where(model.id == record_id, model.tenant_id == tenant_id)
    )
    if result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=REFERENCE_NOT_FOUND_DETAIL,
        )
