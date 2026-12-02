"""Workspace provider connections: save, test and disconnect the accounts the receptionist uses.

Only owners and managers can read or change these, because the credentials are the
workspace's own accounts. Every change and every live test writes an audit entry.
"""

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import ProviderConnection, User
from app.schemas.providers import ProviderCredentialsIn, ProviderFieldOut, ProviderStatusOut
from app.security.audit import record_audit
from app.security.permissions import CONFIG_ROLES
from app.security.secret_box import SecretBoxError, get_secret_box
from app.security.security import get_current_tenant_id, require_role
from app.services import provider_checks
from app.services.provider_catalog import (
    PROVIDERS,
    CredentialValidationError,
    ProviderDefinition,
    UnknownProviderError,
    detect_mode,
    get_provider,
    validate_credentials,
)

router = APIRouter(prefix="/providers", tags=["Providers"])


def _definition(provider: str) -> ProviderDefinition:
    try:
        return get_provider(provider)
    except UnknownProviderError as exc:
        raise HTTPException(status_code=404, detail="Unknown provider") from exc


async def _find(db: AsyncSession, tenant_id: UUID, provider: str) -> ProviderConnection | None:
    result = await db.execute(
        select(ProviderConnection).where(
            ProviderConnection.tenant_id == tenant_id,
            ProviderConnection.provider == provider,
        )
    )
    return result.scalar_one_or_none()


def _status_of(definition: ProviderDefinition, row: ProviderConnection | None) -> ProviderStatusOut:
    if row is None:
        state = "not_connected"
    elif row.last_tested_at is None:
        state = "untested"
    elif row.last_test_ok:
        state = "connected"
    else:
        state = "failed"

    return ProviderStatusOut(
        provider=definition.key,
        label=definition.label,
        description=definition.description,
        status=state,
        configured=row is not None,
        mode=row.mode if row else None,
        fields=[
            ProviderFieldOut(name=f.name, label=f.label, secret=f.secret, hint=f.hint)
            for f in definition.fields
        ],
        last_tested_at=row.last_tested_at if row else None,
        last_test_ok=row.last_test_ok if row else None,
        last_test_message=row.last_test_message if row else None,
        updated_at=row.updated_at if row else None,
    )


@router.get("")
async def list_providers(
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Every provider the workspace can connect, with its status. Secret values are never returned."""
    result = await db.execute(select(ProviderConnection).where(ProviderConnection.tenant_id == tenant_id))
    rows = {row.provider: row for row in result.scalars()}
    return {"items": [_status_of(definition, rows.get(key)) for key, definition in PROVIDERS.items()]}


@router.put("/{provider}", response_model=ProviderStatusOut)
async def save_credentials(
    provider: str,
    data: ProviderCredentialsIn,
    request: Request,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Save or replace the workspace's credentials. Saving clears the previous test result."""
    definition = _definition(provider)
    try:
        cleaned = validate_credentials(definition, data.credentials)
    except CredentialValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.problems) from exc

    row = await _find(db, tenant_id, provider)
    if row is None:
        row = ProviderConnection(tenant_id=tenant_id, provider=provider)
        db.add(row)

    row.encrypted_credentials = get_secret_box().seal(cleaned)
    row.mode = detect_mode(provider, cleaned)
    row.last_tested_at = None
    row.last_test_ok = None
    row.last_test_message = None
    row.updated_by_user_id = current_user.id

    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="provider.credentials_saved",
        resource_type="provider",
        resource_id=provider,
        changes={"provider": provider, "fields": sorted(cleaned)},
    )
    await db.commit()
    await db.refresh(row)
    return _status_of(definition, row)


@router.post("/{provider}/test", response_model=ProviderStatusOut)
async def test_connection(
    provider: str,
    request: Request,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Check the saved credentials against the provider and record the result."""
    definition = _definition(provider)
    row = await _find(db, tenant_id, provider)
    if row is None:
        raise HTTPException(status_code=409, detail="Connect this provider before testing it.")
    try:
        credentials = get_secret_box().open(row.encrypted_credentials)
    except SecretBoxError as exc:
        raise HTTPException(
            status_code=409, detail="The saved credentials cannot be read. Save them again."
        ) from exc

    outcome = await provider_checks.check_provider(provider, credentials)
    row.last_tested_at = datetime.now(timezone.utc).replace(tzinfo=None)
    row.last_test_ok = outcome.ok
    row.last_test_message = outcome.message[:255]

    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="provider.tested",
        resource_type="provider",
        resource_id=provider,
        changes={"provider": provider, "ok": outcome.ok},
    )
    await db.commit()
    await db.refresh(row)
    return _status_of(definition, row)


@router.delete("/{provider}")
async def disconnect(
    provider: str,
    request: Request,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Remove the workspace's credentials for a provider."""
    _definition(provider)
    row = await _find(db, tenant_id, provider)
    if row is None:
        raise HTTPException(status_code=404, detail="Provider is not connected")

    await db.delete(row)
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="provider.disconnected",
        resource_type="provider",
        resource_id=provider,
        changes={"provider": provider},
    )
    await db.commit()
    return {"status": "disconnected"}
