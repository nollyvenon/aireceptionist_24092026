"""Saved connections: sealed secrets, token refresh under a row lock, and provider calls with one retry.

Tokens, instance URLs and webhook URLs are stored only as Fernet ciphertext produced by SecretBox,
keyed by PROVIDER_ENCRYPTION_KEY. A token is refreshed shortly before it expires. The refresh runs
while the connection row is locked, so two workers never spend the same refresh token twice. A
refusal from the provider marks the connection as needing the workspace to connect again.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import TypeVar
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    IntegrationConnection,
    IntegrationExternalRef,
    IntegrationStatusEnum,
)
from app.security.secret_box import SecretBoxError, get_secret_box
from app.services.clock import utc_now
from app.services.integrations import oauth_providers
from app.services.integrations.catalog import (
    CALENDAR_PROVIDERS,
    DEFAULT_NOTIFICATION_EVENTS,
)
from app.services.integrations.oauth_providers import TokenSet
from app.services.integrations.transport import (
    AccessExpiredError,
    AuthorizationRevokedError,
    IntegrationError,
)

REFRESH_MARGIN = timedelta(seconds=120)
RECONNECT_MESSAGE = "The authorization was revoked or has expired. Connect again."
SECRETS_UNREADABLE_MESSAGE = "The saved connection cannot be read with the current encryption key. Connect again."

T = TypeVar("T")


class ConnectionInactiveError(IntegrationError):
    """The connection needs the workspace to connect again, so no call can be made."""

    def __init__(self) -> None:
        super().__init__(RECONNECT_MESSAGE, retryable=False)


@dataclass(frozen=True)
class Access:
    access_token: str
    instance_url: str | None


def seal(values: dict[str, str]) -> str:
    return get_secret_box().seal(values)


def open_secrets(token: str) -> dict[str, str]:
    try:
        return get_secret_box().open(token)
    except SecretBoxError as exc:
        raise IntegrationError(SECRETS_UNREADABLE_MESSAGE, retryable=False) from exc


def _token_values(tokens: TokenSet, previous: dict[str, str]) -> dict[str, str]:
    return {
        "access_token": tokens.access_token,
        "refresh_token": tokens.refresh_token or previous.get("refresh_token", ""),
        "instance_url": tokens.instance_url or previous.get("instance_url", ""),
    }


async def find_connection(
    db: AsyncSession, tenant_id: UUID, provider: str
) -> IntegrationConnection | None:
    result = await db.execute(
        select(IntegrationConnection).where(
            IntegrationConnection.tenant_id == tenant_id,
            IntegrationConnection.provider == provider,
        )
    )
    return result.scalar_one_or_none()


async def list_connections(
    db: AsyncSession, tenant_id: UUID
) -> list[IntegrationConnection]:
    result = await db.execute(
        select(IntegrationConnection).where(
            IntegrationConnection.tenant_id == tenant_id
        )
    )
    return list(result.scalars().all())


async def calendar_connection(
    db: AsyncSession, tenant_id: UUID
) -> IntegrationConnection | None:
    """The workspace's booking calendar. A workspace books into one calendar at a time."""
    result = await db.execute(
        select(IntegrationConnection).where(
            IntegrationConnection.tenant_id == tenant_id,
            IntegrationConnection.provider.in_(CALENDAR_PROVIDERS),
        )
    )
    return result.scalars().first()


async def save_oauth_connection(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    provider: str,
    tokens: TokenSet,
    account: str,
    user_id: UUID | None,
) -> IntegrationConnection:
    """Store a freshly authorized connection. The caller commits.

    A change of account drops the CRM links made under the old account, so a later sync cannot
    update a record that belongs to someone else.
    """
    row = await find_connection(db, tenant_id, provider)
    if row is None:
        row = IntegrationConnection(tenant_id=tenant_id, provider=provider, settings={})
        db.add(row)
    elif row.external_account != account:
        await db.execute(
            delete(IntegrationExternalRef).where(
                IntegrationExternalRef.tenant_id == tenant_id,
                IntegrationExternalRef.provider == provider,
            )
        )
        row.last_synced_at = None
    row.status = IntegrationStatusEnum.CONNECTED
    row.encrypted_secrets = seal(_token_values(tokens, {}))
    row.external_account = account
    row.token_expires_at = tokens.expires_at
    row.last_error = None
    row.connected_by_user_id = user_id
    await db.flush()
    return row


async def save_webhook_connection(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    provider: str,
    webhook_url: str,
    account: str,
    user_id: UUID | None,
) -> IntegrationConnection:
    """Store an incoming webhook URL for a notification channel. The caller commits."""
    row = await find_connection(db, tenant_id, provider)
    if row is None:
        row = IntegrationConnection(
            tenant_id=tenant_id,
            provider=provider,
            settings={"events": list(DEFAULT_NOTIFICATION_EVENTS)},
        )
        db.add(row)
    row.status = IntegrationStatusEnum.CONNECTED
    row.encrypted_secrets = seal({"webhook_url": webhook_url})
    row.external_account = account
    row.token_expires_at = None
    row.last_error = None
    row.connected_by_user_id = user_id
    await db.flush()
    return row


async def access_for(
    db: AsyncSession, connection: IntegrationConnection, *, force: bool = False
) -> Access:
    """A usable access token for the connection, refreshed first when it is close to expiry.

    The row is locked until the caller's transaction ends. A refresh the provider refuses marks the
    connection as needing a reconnect and raises AuthorizationRevokedError.
    """
    locked = (
        await db.execute(
            select(IntegrationConnection)
            .where(IntegrationConnection.id == connection.id)
            .with_for_update()
        )
    ).scalar_one()
    if locked.status != IntegrationStatusEnum.CONNECTED:
        await db.commit()
        raise ConnectionInactiveError()

    secrets = open_secrets(locked.encrypted_secrets)
    still_valid = (
        not force
        and locked.token_expires_at is not None
        and locked.token_expires_at - utc_now() > REFRESH_MARGIN
    )
    if still_valid:
        await db.commit()
        return Access(secrets["access_token"], secrets.get("instance_url") or None)

    refresh_token = secrets.get("refresh_token", "")
    if not refresh_token:
        locked.status = IntegrationStatusEnum.NEEDS_REAUTH
        locked.last_error = RECONNECT_MESSAGE
        await db.commit()
        raise AuthorizationRevokedError()
    try:
        tokens = await oauth_providers.refresh(locked.provider, refresh_token)
    except AuthorizationRevokedError:
        locked.status = IntegrationStatusEnum.NEEDS_REAUTH
        locked.last_error = RECONNECT_MESSAGE
        await db.commit()
        raise
    except IntegrationError as exc:
        locked.last_error = str(exc)[:500]
        await db.commit()
        raise

    locked.encrypted_secrets = seal(_token_values(tokens, secrets))
    locked.token_expires_at = tokens.expires_at
    locked.last_error = None
    await db.commit()
    return Access(
        tokens.access_token, tokens.instance_url or secrets.get("instance_url") or None
    )


async def call_with_access(
    db: AsyncSession,
    connection: IntegrationConnection,
    operation: Callable[[Access], Awaitable[T]],
) -> T:
    """Run one provider operation. A 401 from the provider forces one refresh and one retry."""
    access = await access_for(db, connection)
    try:
        return await operation(access)
    except AccessExpiredError:
        access = await access_for(db, connection, force=True)
        return await operation(access)


def webhook_url_of(connection: IntegrationConnection) -> str:
    """The incoming webhook URL of a notification connection."""
    url = open_secrets(connection.encrypted_secrets).get("webhook_url", "")
    if not url:
        raise IntegrationError(SECRETS_UNREADABLE_MESSAGE, retryable=False)
    return url
