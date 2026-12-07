"""Third-party integrations: calendars, Slack and Teams, Salesforce and HubSpot, and outbound webhooks.

Owners and managers connect and manage every integration, because each one is the workspace's own account
or channel. The OAuth callback is the one route a browser reaches without the API bearer token. It is
trusted only through the signed, expiring state that this API issued to the same user moments earlier, and
it re-checks that user before it saves anything.

Every connection change writes an audit entry. Secret values are never returned after they are saved.
"""

import logging
from urllib.parse import urlencode, urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.models import (
    IntegrationConnection,
    IntegrationDelivery,
    IntegrationExternalRef,
    IntegrationStatusEnum,
    OutboundWebhookEndpoint,
    User,
)
from app.schemas.integrations import (
    DeliveryListOut,
    DeliveryOut,
    DisconnectOut,
    EventTypesOut,
    IntegrationListOut,
    IntegrationStatusOut,
    NotificationSettingsIn,
    OAuthStartOut,
    OutboundWebhookCreate,
    OutboundWebhookCreatedOut,
    OutboundWebhookListOut,
    OutboundWebhookOut,
    OutboundWebhookSecretOut,
    OutboundWebhookUpdate,
    ProviderActionOut,
    WebhookUrlIn,
)
from app.security.audit import record_audit
from app.security.feature_gate import require_integrations_module
from app.security.permissions import CONFIG_ROLES
from app.security.security import get_current_tenant_id, load_active_user, require_role
from app.services.call_lifecycle import PublicUrlNotConfiguredError
from app.services.clock import utc_now
from app.services.integrations import oauth_providers
from app.services.integrations.catalog import (
    AUTH_OAUTH,
    DESTINATION_WEBHOOK,
    INTEGRATIONS,
    KIND_CALENDAR,
    KIND_CRM,
    KIND_NOTIFICATION,
    SUBSCRIBABLE_EVENTS,
    IntegrationInfo,
    UnknownIntegrationError,
    get_integration,
)
from app.services.integrations.connections import (
    call_with_access,
    calendar_connection,
    find_connection,
    list_connections,
    open_secrets,
    save_oauth_connection,
    save_webhook_connection,
    seal,
)
from app.services.integrations.crm_sync import EPOCH
from app.services.integrations.events import stage_test_delivery
from app.services.integrations.jobs import crm_sync_in_flight, stage_crm_sync
from app.services.integrations.notifications import (
    NotificationUrlError,
    validate_notification_url,
)
from app.services.integrations.oauth_providers import (
    OAuthNotConfiguredError,
    OAUTH_PROVIDERS,
    account_label,
    authorization_url,
    exchange_code,
    revoke,
)
from app.services.integrations.oauth_state import (
    InvalidOAuthStateError,
    issue_state,
    verify_state,
)
from app.services.integrations.transport import (
    AuthorizationRevokedError,
    IntegrationError,
)
from app.services.integrations.webhooks import (
    EndpointUrlError,
    new_signing_secret,
    validate_endpoint_url,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/integrations",
    tags=["Integrations"],
    dependencies=[Depends(require_integrations_module)],
)

SETTINGS_PAGE = "/dashboard/settings/integrations"
ENDPOINT_NOT_FOUND = "Webhook endpoint not found"
DELIVERY_PAGE_LIMIT = 100


def _info(provider: str) -> IntegrationInfo:
    try:
        return get_integration(provider)
    except UnknownIntegrationError as exc:
        raise HTTPException(status_code=404, detail="Unknown integration") from exc


def _oauth_info(provider: str) -> IntegrationInfo:
    info = _info(provider)
    if info.auth != AUTH_OAUTH:
        raise HTTPException(
            status_code=400,
            detail=f"{info.label} connects with a webhook URL, not OAuth.",
        )
    return info


def _notification_info(provider: str) -> IntegrationInfo:
    info = _info(provider)
    if info.kind != KIND_NOTIFICATION:
        raise HTTPException(
            status_code=400, detail=f"{info.label} is not a notification channel."
        )
    return info


def _crm_info(provider: str) -> IntegrationInfo:
    info = _info(provider)
    if info.kind != KIND_CRM:
        raise HTTPException(
            status_code=400, detail=f"{info.label} is not a CRM integration."
        )
    return info


def _platform_ready(provider: str) -> bool:
    try:
        oauth_providers.oauth_app(provider)
    except OAuthNotConfiguredError:
        return False
    return True


def _status_out(
    info: IntegrationInfo, row: IntegrationConnection | None, linked: int | None
) -> IntegrationStatusOut:
    state = "not_connected" if row is None else row.status
    events: list[str] = []
    if row is not None and info.kind == KIND_NOTIFICATION:
        events = list((row.settings or {}).get("events", []))
    return IntegrationStatusOut(
        provider=info.key,
        label=info.label,
        description=info.description,
        kind=info.kind,
        auth=info.auth,
        available=_platform_ready(info.key) if info.auth == AUTH_OAUTH else True,
        status=state,
        external_account=row.external_account if row else None,
        connected_at=row.created_at if row else None,
        last_synced_at=row.last_synced_at if row else None,
        last_error=row.last_error if row else None,
        events=events,
        linked_records=linked if info.kind == KIND_CRM else None,
    )


def _endpoint_out(endpoint: OutboundWebhookEndpoint) -> OutboundWebhookOut:
    return OutboundWebhookOut(
        id=endpoint.id,
        name=endpoint.name,
        url_host=endpoint.url_host,
        events=list(endpoint.events),
        is_active=endpoint.is_active,
        created_at=endpoint.created_at,
        updated_at=endpoint.updated_at,
    )


def _endpoint_secrets(endpoint: OutboundWebhookEndpoint) -> dict[str, str]:
    """The endpoint's sealed URL and signing secret. A value that cannot be decrypted is a conflict, not a crash."""
    try:
        return open_secrets(endpoint.encrypted_secrets)
    except IntegrationError as exc:
        raise HTTPException(
            status_code=409,
            detail="The saved signing secret cannot be read. Delete this endpoint and create it again.",
        ) from exc


async def _endpoint_for(
    db: AsyncSession, tenant_id: UUID, endpoint_id: UUID
) -> OutboundWebhookEndpoint:
    endpoint = (
        await db.execute(
            select(OutboundWebhookEndpoint).where(
                OutboundWebhookEndpoint.id == endpoint_id,
                OutboundWebhookEndpoint.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if endpoint is None:
        raise HTTPException(status_code=404, detail=ENDPOINT_NOT_FOUND)
    return endpoint


def _settings_redirect(
    provider: str, result: str, reason: str | None = None
) -> RedirectResponse:
    """Send the browser back to the web settings page. The page shows fixed messages keyed by these values."""
    params = {"provider": provider, "result": result}
    if reason:
        params["reason"] = reason
    base = settings.FRONTEND_URL.rstrip("/")
    return RedirectResponse(
        url=f"{base}{SETTINGS_PAGE}?{urlencode(params)}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


def _failure_redirect(provider: str, reason: str) -> RedirectResponse:
    return _settings_redirect(provider, "error", reason)


@router.get("", response_model=IntegrationListOut)
async def list_integrations(
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Every integration the workspace can connect, with its status. No secret values are returned."""
    rows = {row.provider: row for row in await list_connections(db, tenant_id)}
    linked_result = await db.execute(
        select(IntegrationExternalRef.provider, func.count(IntegrationExternalRef.id))
        .where(IntegrationExternalRef.tenant_id == tenant_id)
        .group_by(IntegrationExternalRef.provider)
    )
    linked = {provider: count for provider, count in linked_result.all()}
    return IntegrationListOut(
        items=[
            _status_out(info, rows.get(key), linked.get(key))
            for key, info in INTEGRATIONS.items()
        ]
    )


@router.get("/events", response_model=EventTypesOut)
async def list_event_types(current_user: User = Depends(require_role(*CONFIG_ROLES))):
    """The event types a webhook endpoint or notification channel can subscribe to."""
    return EventTypesOut(items=list(SUBSCRIBABLE_EVENTS))


@router.post("/{provider}/oauth/start", response_model=OAuthStartOut)
async def start_oauth(
    provider: str,
    request: Request,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Start the provider's consent flow. The browser is sent to the returned URL."""
    info = _oauth_info(provider)
    if info.kind == KIND_CALENDAR:
        booking = await calendar_connection(db, tenant_id)
        if booking is not None and booking.provider != provider:
            raise HTTPException(
                status_code=409,
                detail=f"{get_integration(booking.provider).label} is already the booking calendar. Disconnect it first.",
            )
    try:
        state = issue_state(
            tenant_id=tenant_id,
            user_id=current_user.id,
            provider=provider,
            now=utc_now(),
        )
        url = authorization_url(provider, state)
    except OAuthNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except PublicUrlNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return OAuthStartOut(authorization_url=url)


@router.get("/oauth/callback")
async def oauth_callback(
    request: Request,
    code: str | None = Query(default=None, max_length=2048),
    state: str | None = Query(default=None, max_length=2048),
    error: str | None = Query(default=None, max_length=128),
    db: AsyncSession = Depends(get_db),
):
    """Receive the provider's redirect, exchange the code, and save the connection for the workspace that started it."""
    if not state:
        return _settings_redirect("", "error", "invalid_state")
    try:
        verified = verify_state(state, now=utc_now())
    except InvalidOAuthStateError:
        return _settings_redirect("", "error", "invalid_state")
    provider = verified.provider
    if provider not in OAUTH_PROVIDERS:
        return _settings_redirect("", "error", "invalid_state")
    if error:
        return _failure_redirect(provider, "denied")
    if not code:
        return _failure_redirect(provider, "missing_code")

    user = await load_active_user(db, str(verified.user_id))
    if (
        user is None
        or user.tenant_id != verified.tenant_id
        or user.role not in CONFIG_ROLES
    ):
        return _failure_redirect(provider, "not_allowed")

    info = get_integration(provider)
    try:
        tokens = await exchange_code(provider, code)
        account = await account_label(
            provider, tokens.access_token, tokens.instance_url
        )
    except IntegrationError as exc:
        logger.warning("OAuth exchange failed for %s: %s", provider, exc)
        return _failure_redirect(provider, "exchange_failed")

    if info.kind == KIND_CALENDAR:
        booking = await calendar_connection(db, verified.tenant_id)
        if booking is not None and booking.provider != provider:
            return _failure_redirect(provider, "other_calendar_connected")

    await save_oauth_connection(
        db,
        tenant_id=verified.tenant_id,
        provider=provider,
        tokens=tokens,
        account=account,
        user_id=user.id,
    )
    await record_audit(
        db,
        request=request,
        tenant_id=verified.tenant_id,
        user_id=user.id,
        action="integration.connected",
        resource_type="integration",
        resource_id=provider,
        changes={"provider": provider},
    )
    await db.commit()
    return _settings_redirect(provider, "connected")


@router.put("/{provider}/webhook-url", response_model=IntegrationStatusOut)
async def save_webhook_url(
    provider: str,
    data: WebhookUrlIn,
    request: Request,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Connect Slack or Teams with an incoming webhook URL. The URL is checked against the provider's host."""
    info = _notification_info(provider)
    try:
        url = validate_notification_url(provider, data.webhook_url)
    except NotificationUrlError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    row = await save_webhook_connection(
        db,
        tenant_id=tenant_id,
        provider=provider,
        webhook_url=url,
        account=urlsplit(url).hostname or info.label,
        user_id=current_user.id,
    )
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="integration.connected",
        resource_type="integration",
        resource_id=provider,
        changes={"provider": provider},
    )
    await db.commit()
    await db.refresh(row)
    return _status_out(info, row, None)


@router.patch("/{provider}/settings", response_model=IntegrationStatusOut)
async def update_notification_settings(
    provider: str,
    data: NotificationSettingsIn,
    request: Request,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Choose which events a notification channel receives."""
    info = _notification_info(provider)
    row = await find_connection(db, tenant_id, provider)
    if row is None:
        raise HTTPException(
            status_code=409, detail=f"Connect {info.label} before choosing its events."
        )
    row.settings = {**(row.settings or {}), "events": list(data.events)}
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="integration.settings_changed",
        resource_type="integration",
        resource_id=provider,
        changes={"provider": provider, "events": list(data.events)},
    )
    await db.commit()
    await db.refresh(row)
    return _status_out(info, row, None)


@router.post("/{provider}/test", response_model=ProviderActionOut)
async def test_integration(
    provider: str,
    request: Request,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Check a connection. Notification channels receive a test message; OAuth connections make one account call."""
    info = _info(provider)
    row = await find_connection(db, tenant_id, provider)
    if row is None:
        raise HTTPException(
            status_code=409, detail=f"Connect {info.label} before testing it."
        )

    if info.kind == KIND_NOTIFICATION:
        delivery = await stage_test_delivery(
            db, tenant_id=tenant_id, destination_kind=provider, destination_id=provider
        )
        await db.commit()
        return ProviderActionOut(
            status="queued",
            message=f"A test message is queued for {info.label}.",
            delivery_id=delivery.id,
        )

    try:
        label = await call_with_access(
            db,
            row,
            lambda access: account_label(
                provider, access.access_token, access.instance_url
            ),
        )
    except AuthorizationRevokedError:
        await db.commit()
        return ProviderActionOut(
            status="needs_reauth",
            message=f"{info.label} refused the saved authorization. Connect again.",
        )
    except IntegrationError as exc:
        await db.commit()
        return ProviderActionOut(status="failed", message=str(exc))
    await db.commit()
    return ProviderActionOut(status="connected", message=f"Connected as {label}.")


@router.post("/{provider}/sync", response_model=ProviderActionOut)
async def sync_contacts(
    provider: str,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Queue a contact sync with a CRM. A sync already queued or running is not queued twice."""
    info = _crm_info(provider)
    row = await find_connection(db, tenant_id, provider)
    if row is None or row.status != IntegrationStatusEnum.CONNECTED:
        raise HTTPException(
            status_code=409, detail=f"Connect {info.label} before syncing contacts."
        )
    if await crm_sync_in_flight(db, tenant_id, provider):
        raise HTTPException(
            status_code=409, detail=f"A {info.label} sync is already queued or running."
        )
    stage_crm_sync(
        db, tenant_id=tenant_id, provider=provider, since=row.last_synced_at or EPOCH
    )
    await db.commit()
    return ProviderActionOut(
        status="queued", message=f"Contact sync with {info.label} is queued."
    )


@router.delete("/{provider}", response_model=DisconnectOut)
async def disconnect(
    provider: str,
    request: Request,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Disconnect a provider. OAuth grants are revoked at the provider where it supports revocation, then the local tokens are removed."""
    info = _info(provider)
    row = await find_connection(db, tenant_id, provider)
    if row is None:
        raise HTTPException(status_code=404, detail=f"{info.label} is not connected")

    revoked_at_provider = False
    if info.auth == AUTH_OAUTH:
        try:
            secrets = open_secrets(row.encrypted_secrets)
            revoked_at_provider = await revoke(
                provider,
                secrets.get("refresh_token") or None,
                secrets.get("access_token", ""),
            )
        except IntegrationError as exc:
            logger.warning("Provider revocation failed for %s: %s", provider, exc)
            revoked_at_provider = False

    if info.kind == KIND_CRM:
        await db.execute(
            delete(IntegrationExternalRef).where(
                IntegrationExternalRef.tenant_id == tenant_id,
                IntegrationExternalRef.provider == provider,
            )
        )
    await db.delete(row)
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="integration.disconnected",
        resource_type="integration",
        resource_id=provider,
        changes={"provider": provider, "revoked_at_provider": revoked_at_provider},
    )
    await db.commit()
    return DisconnectOut(status="disconnected", revoked_at_provider=revoked_at_provider)


# ---------------------------------------------------------------- outbound webhooks


@router.get("/outbound-webhooks", response_model=OutboundWebhookListOut)
async def list_outbound_webhooks(
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Webhook endpoints for the workspace. Only the host of each URL is shown, because the full URL can carry a credential."""
    result = await db.execute(
        select(OutboundWebhookEndpoint)
        .where(OutboundWebhookEndpoint.tenant_id == tenant_id)
        .order_by(OutboundWebhookEndpoint.created_at)
    )
    return OutboundWebhookListOut(
        items=[_endpoint_out(endpoint) for endpoint in result.scalars().all()]
    )


@router.post(
    "/outbound-webhooks",
    response_model=OutboundWebhookCreatedOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_outbound_webhook(
    data: OutboundWebhookCreate,
    request: Request,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Create a signed webhook endpoint. The signing secret is returned once."""
    try:
        url, host = validate_endpoint_url(data.url)
    except EndpointUrlError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    secret = new_signing_secret()
    endpoint = OutboundWebhookEndpoint(
        tenant_id=tenant_id,
        name=data.name,
        url_host=host,
        encrypted_secrets=seal({"url": url, "secret": secret}),
        events=list(data.events),
        is_active=True,
        created_by_user_id=current_user.id,
    )
    db.add(endpoint)
    await db.flush()
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="integration.webhook_created",
        resource_type="outbound_webhook",
        resource_id=str(endpoint.id),
        changes={"host": host, "events": list(data.events)},
    )
    await db.commit()
    await db.refresh(endpoint)
    return OutboundWebhookCreatedOut(
        **_endpoint_out(endpoint).model_dump(), signing_secret=secret
    )


@router.patch("/outbound-webhooks/{endpoint_id}", response_model=OutboundWebhookOut)
async def update_outbound_webhook(
    endpoint_id: UUID,
    data: OutboundWebhookUpdate,
    request: Request,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Change an endpoint's name, URL, subscribed events or active state. Changing the URL keeps the signing secret."""
    endpoint = await _endpoint_for(db, tenant_id, endpoint_id)
    changes = data.model_dump(exclude_unset=True)
    if data.name is not None:
        endpoint.name = data.name.strip()
    if data.events is not None:
        endpoint.events = list(data.events)
    if data.is_active is not None:
        endpoint.is_active = data.is_active
    if data.url is not None:
        try:
            url, host = validate_endpoint_url(data.url)
        except EndpointUrlError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        secrets = _endpoint_secrets(endpoint)
        endpoint.encrypted_secrets = seal({"url": url, "secret": secrets["secret"]})
        endpoint.url_host = host
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="integration.webhook_updated",
        resource_type="outbound_webhook",
        resource_id=str(endpoint.id),
        changes={"fields": sorted(changes)},
    )
    await db.commit()
    await db.refresh(endpoint)
    return _endpoint_out(endpoint)


@router.post(
    "/outbound-webhooks/{endpoint_id}/rotate-secret",
    response_model=OutboundWebhookSecretOut,
)
async def rotate_outbound_secret(
    endpoint_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Issue a new signing secret. The old secret stops verifying as soon as the receiver updates its copy."""
    endpoint = await _endpoint_for(db, tenant_id, endpoint_id)
    secrets = _endpoint_secrets(endpoint)
    secret = new_signing_secret()
    endpoint.encrypted_secrets = seal({"url": secrets["url"], "secret": secret})
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="integration.webhook_secret_rotated",
        resource_type="outbound_webhook",
        resource_id=str(endpoint.id),
        changes={"host": endpoint.url_host},
    )
    await db.commit()
    return OutboundWebhookSecretOut(id=endpoint.id, signing_secret=secret)


@router.delete("/outbound-webhooks/{endpoint_id}")
async def delete_outbound_webhook(
    endpoint_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete an endpoint. Its delivery history stays for audit."""
    endpoint = await _endpoint_for(db, tenant_id, endpoint_id)
    await db.delete(endpoint)
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="integration.webhook_deleted",
        resource_type="outbound_webhook",
        resource_id=str(endpoint_id),
        changes={"host": endpoint.url_host},
    )
    await db.commit()
    return {"status": "deleted"}


@router.post("/outbound-webhooks/{endpoint_id}/test", response_model=ProviderActionOut)
async def test_outbound_webhook(
    endpoint_id: UUID,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Send a test ping to the endpoint. The ping is signed like any other delivery."""
    endpoint = await _endpoint_for(db, tenant_id, endpoint_id)
    delivery = await stage_test_delivery(
        db,
        tenant_id=tenant_id,
        destination_kind=DESTINATION_WEBHOOK,
        destination_id=str(endpoint.id),
    )
    await db.commit()
    return ProviderActionOut(
        status="queued", message="A test ping is queued.", delivery_id=delivery.id
    )


@router.get(
    "/outbound-webhooks/{endpoint_id}/deliveries", response_model=DeliveryListOut
)
async def list_deliveries(
    endpoint_id: UUID,
    limit: int = Query(default=50, ge=1, le=DELIVERY_PAGE_LIMIT),
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """The most recent deliveries to an endpoint, newest first."""
    await _endpoint_for(db, tenant_id, endpoint_id)
    result = await db.execute(
        select(IntegrationDelivery)
        .where(
            IntegrationDelivery.tenant_id == tenant_id,
            IntegrationDelivery.destination_kind == DESTINATION_WEBHOOK,
            IntegrationDelivery.destination_id == str(endpoint_id),
        )
        .order_by(IntegrationDelivery.created_at.desc())
        .limit(limit)
    )
    items = [
        DeliveryOut(
            id=row.id,
            event_id=row.event_id,
            event_type=row.event_type,
            status=row.status,
            attempts=row.attempts,
            response_status=row.response_status,
            last_error=row.last_error,
            created_at=row.created_at,
            delivered_at=row.delivered_at,
        )
        for row in result.scalars().all()
    ]
    return DeliveryListOut(items=items)
