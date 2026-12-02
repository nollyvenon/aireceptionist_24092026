"""Load a workspace's saved provider credentials, decrypted, and only for that workspace."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import ProviderConnection
from app.security.secret_box import SecretBoxError, get_secret_box
from app.services.provider_catalog import get_provider
from app.services.provider_errors import ProviderNotConfiguredError


async def find_connection(db: AsyncSession, tenant_id: UUID, provider: str) -> ProviderConnection | None:
    result = await db.execute(
        select(ProviderConnection).where(
            ProviderConnection.tenant_id == tenant_id,
            ProviderConnection.provider == provider,
        )
    )
    return result.scalar_one_or_none()


async def load_provider_credentials(db: AsyncSession, tenant_id: UUID, provider: str) -> dict[str, str]:
    """Return the decrypted credentials this workspace saved for the provider."""
    label = get_provider(provider).label
    row = await find_connection(db, tenant_id, provider)
    if row is None:
        raise ProviderNotConfiguredError(
            f"{label} is not connected. Add its credentials under Settings > Providers."
        )
    try:
        return get_secret_box().open(row.encrypted_credentials)
    except SecretBoxError as exc:
        raise ProviderNotConfiguredError(
            f"The saved {label} credentials cannot be decrypted. Save them again under Settings > Providers."
        ) from exc
