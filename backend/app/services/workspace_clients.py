"""Builds provider clients from a workspace's own saved credentials.

Each function loads the workspace's connection, so a tenant never uses another tenant's
account. Callers that need a provider get ProviderNotConfiguredError when it is not connected.
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.ai_service import AIService
from app.services.provider_credentials import find_connection, load_provider_credentials
from app.services.twilio_service import TwilioService


@dataclass(frozen=True)
class TwilioCredentials:
    account_sid: str
    auth_token: str


async def twilio_credentials(db: AsyncSession, tenant_id: UUID) -> TwilioCredentials:
    """The workspace's Twilio account SID and auth token, used to place calls and verify webhooks."""
    credentials = await load_provider_credentials(db, tenant_id, "twilio")
    return TwilioCredentials(account_sid=credentials["account_sid"], auth_token=credentials["auth_token"])


async def build_twilio_service(db: AsyncSession, tenant_id: UUID) -> TwilioService:
    creds = await twilio_credentials(db, tenant_id)
    return TwilioService(account_sid=creds.account_sid, auth_token=creds.auth_token)


async def build_ai_service(db: AsyncSession, tenant_id: UUID) -> AIService:
    credentials = await load_provider_credentials(db, tenant_id, "openai")
    return AIService(api_key=credentials["api_key"])


async def optional_ai_service(db: AsyncSession, tenant_id: UUID) -> AIService | None:
    """The workspace's AI service, or None when OpenAI is not connected.

    Only a missing connection returns None. A saved key that cannot be decrypted still raises,
    so a broken configuration is never silently treated as "not connected".
    """
    if await find_connection(db, tenant_id, "openai") is None:
        return None
    return await build_ai_service(db, tenant_id)
