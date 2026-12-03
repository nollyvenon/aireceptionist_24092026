"""Outbound message channels. Each channel turns one message into one provider call.

SMS and WhatsApp go through the workspace's own Twilio account. Email goes through the SMTP
server in settings. A provider refusal raises ChannelError and is recorded on the message, never
silently dropped. The SMTP and WhatsApp paths are verified against recorded fixtures only: no live
account was available when they were built, so their release status is live-unverified.
"""

import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Callable, Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.models import MessageChannelEnum, PhoneNumber
from app.services.call_lifecycle import PublicUrlNotConfiguredError, public_url
from app.services.provider_errors import ProviderNotConfiguredError
from app.services.twilio_service import TwilioService
from app.services.workspace_clients import build_twilio_service

logger = logging.getLogger(__name__)

STATUS_CALLBACK_PATH = "/api/v1/messaging/twilio/status"
SMTP_TIMEOUT_SECONDS = 30.0
WHATSAPP_PREFIX = "whatsapp:"


class ChannelError(Exception):
    """The provider refused the message or could not be reached."""


@dataclass(frozen=True)
class SendResult:
    provider_message_id: str


class Channel(Protocol):
    def send(self, to: str, body: str, subject: str | None) -> SendResult: ...


class TwilioMessageChannel:
    """SMS, or WhatsApp when prefix is set. Twilio reports later delivery changes to the status callback."""

    def __init__(self, twilio: TwilioService, from_number: str, status_callback: str, prefix: str = "") -> None:
        self._twilio = twilio
        self._from = f"{prefix}{from_number}"
        self._status_callback = status_callback
        self._prefix = prefix

    def send(self, to: str, body: str, subject: str | None) -> SendResult:
        try:
            sid = self._twilio.send_message(
                self._from, f"{self._prefix}{to}", body, status_callback=self._status_callback
            )
        except ProviderNotConfiguredError:
            raise
        except Exception as exc:  # noqa: BLE001 - every provider failure is recorded against the message
            raise ChannelError(f"Twilio did not accept the message: {type(exc).__name__}") from exc
        return SendResult(provider_message_id=sid)


class EmailChannel:
    """Plain-text email over SMTP with STARTTLS. The factory is injectable so tests use a recorded server."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        username: str,
        password: str,
        sender: str,
        smtp_factory: Callable[..., smtplib.SMTP] = smtplib.SMTP,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._sender = sender
        self._smtp_factory = smtp_factory

    def send(self, to: str, body: str, subject: str | None) -> SendResult:
        if not subject:
            raise ChannelError("Email needs a subject")
        domain = self._sender.rsplit("@", 1)[-1] if "@" in self._sender else None
        message_id = make_msgid(domain=domain)
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self._sender
        message["To"] = to
        message["Message-ID"] = message_id
        message.set_content(body)
        try:
            with self._smtp_factory(self._host, self._port, timeout=SMTP_TIMEOUT_SECONDS) as server:
                server.starttls()
                if self._username:
                    server.login(self._username, self._password)
                server.send_message(message)
        except (smtplib.SMTPException, OSError) as exc:
            raise ChannelError(f"The mail server did not accept the message: {type(exc).__name__}") from exc
        return SendResult(provider_message_id=message_id)


async def _sender_number(db: AsyncSession, tenant_id: UUID) -> str:
    result = await db.execute(
        select(PhoneNumber.number)
        .where(PhoneNumber.tenant_id == tenant_id, PhoneNumber.is_active.is_(True))
        .order_by(PhoneNumber.created_at)
        .limit(1)
    )
    number = result.scalar_one_or_none()
    if number is None:
        raise ProviderNotConfiguredError("Add an active phone number before sending texts.")
    return number


async def build_channel(db: AsyncSession, tenant_id: UUID, channel: str) -> Channel:
    """The channel adapter for one workspace. Missing provider setup raises ProviderNotConfiguredError."""
    if channel == MessageChannelEnum.EMAIL:
        if not settings.SMTP_SERVER or not settings.SMTP_USER:
            raise ProviderNotConfiguredError("Email sending is not configured on this server.")
        return EmailChannel(
            host=settings.SMTP_SERVER,
            port=settings.SMTP_PORT,
            username=settings.SMTP_USER,
            password=settings.SMTP_PASSWORD,
            sender=settings.SMTP_USER,
        )
    if channel not in (MessageChannelEnum.SMS, MessageChannelEnum.WHATSAPP):
        raise ProviderNotConfiguredError(f"Unknown channel: {channel}")
    try:
        callback = public_url(STATUS_CALLBACK_PATH)
    except PublicUrlNotConfiguredError as exc:
        raise ProviderNotConfiguredError(str(exc)) from exc
    twilio = await build_twilio_service(db, tenant_id)
    number = await _sender_number(db, tenant_id)
    prefix = WHATSAPP_PREFIX if channel == MessageChannelEnum.WHATSAPP else ""
    return TwilioMessageChannel(twilio, number, callback, prefix=prefix)
