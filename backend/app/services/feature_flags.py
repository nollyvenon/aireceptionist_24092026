"""Platform feature flags. A flag has a global value. A tenant override replaces the global value for that tenant only.

Effective value for a tenant = its override when one exists, otherwise the global value.
"""

from uuid import UUID, uuid4

from fastapi import HTTPException, Request, status
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.models import FeatureFlag, FeatureFlagOverride, Tenant, User
from app.services.clock import utc_now
from app.services.platform_audit import changed_fields, record_platform_action


def _flag_query():
    # populate_existing: the session can hold the flag from an earlier read in the same request, and its
    # overrides collection must reflect the row written since then.
    return select(FeatureFlag).options(selectinload(FeatureFlag.overrides)).execution_options(populate_existing=True)


async def list_flags(db: AsyncSession) -> list[FeatureFlag]:
    result = await db.execute(_flag_query().order_by(FeatureFlag.key))
    return list(result.scalars().all())


async def get_flag(db: AsyncSession, key: str) -> FeatureFlag:
    flag = (
        await db.execute(_flag_query().where(FeatureFlag.key == key))
    ).scalar_one_or_none()
    if flag is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feature flag not found")
    return flag


async def upsert_flag(
    db: AsyncSession,
    *,
    request: Request,
    actor: User,
    key: str,
    is_enabled: bool,
    description: str | None,
) -> FeatureFlag:
    existing = (
        await db.execute(select(FeatureFlag).where(FeatureFlag.key == key))
    ).scalar_one_or_none()
    now = utc_now()

    if existing is None:
        flag = FeatureFlag(
            id=uuid4(),
            key=key,
            description=description or "",
            is_enabled=is_enabled,
            created_at=now,
            updated_at=now,
        )
        db.add(flag)
        changes = {"created": {"description": flag.description, "is_enabled": is_enabled}}
        action = "feature_flag.created"
    else:
        before = {"description": existing.description, "is_enabled": existing.is_enabled}
        if description is not None:
            existing.description = description
        existing.is_enabled = is_enabled
        existing.updated_at = now
        changes = changed_fields(before, {"description": existing.description, "is_enabled": existing.is_enabled})
        action = "feature_flag.updated"

    record_platform_action(
        db,
        request=request,
        actor_user_id=actor.id,
        action=action,
        target_type="feature_flag",
        target_id=key,
        changes=changes,
    )
    await db.commit()
    return await get_flag(db, key)


async def set_override(
    db: AsyncSession,
    *,
    request: Request,
    actor: User,
    key: str,
    tenant_id: UUID,
    is_enabled: bool,
) -> FeatureFlag:
    flag = await get_flag(db, key)
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")

    override = (
        await db.execute(
            select(FeatureFlagOverride).where(
                FeatureFlagOverride.flag_id == flag.id,
                FeatureFlagOverride.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    now = utc_now()
    if override is None:
        db.add(
            FeatureFlagOverride(
                id=uuid4(),
                flag_id=flag.id,
                tenant_id=tenant_id,
                is_enabled=is_enabled,
                created_at=now,
                updated_at=now,
            )
        )
        changes = {"is_enabled": {"from": None, "to": is_enabled}}
    else:
        changes = changed_fields({"is_enabled": override.is_enabled}, {"is_enabled": is_enabled})
        override.is_enabled = is_enabled
        override.updated_at = now

    record_platform_action(
        db,
        request=request,
        actor_user_id=actor.id,
        action="feature_flag.override_set",
        target_type="feature_flag",
        target_id=key,
        tenant_id=tenant_id,
        changes=changes,
    )
    await db.commit()
    return await get_flag(db, key)


async def remove_override(
    db: AsyncSession,
    *,
    request: Request,
    actor: User,
    key: str,
    tenant_id: UUID,
) -> FeatureFlag:
    flag = await get_flag(db, key)
    override = (
        await db.execute(
            select(FeatureFlagOverride).where(
                FeatureFlagOverride.flag_id == flag.id,
                FeatureFlagOverride.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if override is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No override for this tenant")

    removed_value = override.is_enabled
    await db.delete(override)
    record_platform_action(
        db,
        request=request,
        actor_user_id=actor.id,
        action="feature_flag.override_removed",
        target_type="feature_flag",
        target_id=key,
        tenant_id=tenant_id,
        changes={"is_enabled": {"from": removed_value, "to": None}},
    )
    await db.commit()
    return await get_flag(db, key)


async def effective_flags(db: AsyncSession, tenant_id: UUID) -> dict[str, bool]:
    """Every flag's value for one tenant, keyed by flag key."""
    result = await db.execute(
        select(FeatureFlag.key, FeatureFlag.is_enabled, FeatureFlagOverride.is_enabled)
        .outerjoin(
            FeatureFlagOverride,
            and_(
                FeatureFlagOverride.flag_id == FeatureFlag.id,
                FeatureFlagOverride.tenant_id == tenant_id,
            ),
        )
        .order_by(FeatureFlag.key)
    )
    flags: dict[str, bool] = {}
    for key, global_value, override_value in result.all():
        flags[key] = bool(override_value) if override_value is not None else bool(global_value)
    return flags
