"""Push notifications through Firebase Cloud Messaging (HTTP v1).

A device registers its push token for the signed-in account. A push is sent only when the server has a Firebase
project and a service-account file (FCM_PROJECT_ID and FCM_SERVICE_ACCOUNT_FILE). Without them nothing is sent,
and callers are told so, rather than reporting a delivery that never happened.

Pushes carry no message content. They say that something happened and name the conversation; the app then reads
the detail over the authenticated API.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from time import time
from uuid import UUID, uuid4

import httpx
import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.models import Device
from app.security.secret_box import SecretBoxError, get_secret_box
from app.services.clock import utc_now

logger = logging.getLogger(__name__)

FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
FCM_SEND_URL = "https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
DEFAULT_TOKEN_URI = "https://oauth2.googleapis.com/token"
JWT_BEARER_GRANT = "urn:ietf:params:oauth:grant-type:jwt-bearer"
ASSERTION_LIFETIME_SECONDS = 3600
REQUEST_TIMEOUT_SECONDS = 10.0
INVALID_TOKEN_STATUS = "INVALID_ARGUMENT"
UNREGISTERED_ERROR_CODE = "UNREGISTERED"

# Transport used for calls to Google. None uses the network; the test suite substitutes a recorded transport.
HTTP_TRANSPORT: httpx.AsyncBaseTransport | None = None


class PushNotConfiguredError(Exception):
    """This server has no usable Firebase project or service account, so no push can be sent."""


class PushUnavailableError(Exception):
    """Google's token service could not be reached, or it refused this server's credentials."""


class FcmOutcome(Enum):
    DELIVERED = "delivered"
    INVALID_TOKEN = "invalid_token"
    FAILED = "failed"


@dataclass(frozen=True)
class PushSummary:
    delivered: int = 0
    removed: int = 0
    failed: int = 0


@dataclass(frozen=True)
class ServiceAccount:
    client_email: str
    private_key: str
    token_uri: str


def hash_push_token(push_token: str) -> str:
    return hashlib.sha256(push_token.encode("utf-8")).hexdigest()


def push_configured() -> bool:
    path = settings.FCM_SERVICE_ACCOUNT_FILE
    return bool(settings.FCM_PROJECT_ID and path and Path(path).is_file())


def load_service_account(path: str) -> ServiceAccount:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return ServiceAccount(
            client_email=str(data["client_email"]),
            private_key=str(data["private_key"]),
            token_uri=str(data.get("token_uri") or DEFAULT_TOKEN_URI),
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise PushNotConfiguredError("The Firebase service account file cannot be read.") from exc


def _error_body(response: httpx.Response) -> dict | None:
    try:
        body = response.json()
    except ValueError:
        return None
    error = body.get("error") if isinstance(body, dict) else None
    return error if isinstance(error, dict) else None


def _is_invalid_token(response: httpx.Response) -> bool:
    """True when Google says the device no longer accepts pushes, so its registration should be removed."""
    error = _error_body(response)
    if error is None:
        return False
    details = error.get("details") or []
    codes = {str(item.get("errorCode")) for item in details if isinstance(item, dict)}
    if UNREGISTERED_ERROR_CODE in codes:
        return True
    return error.get("status") == INVALID_TOKEN_STATUS and "registration token" in str(error.get("message", "")).lower()


class FcmClient:
    """Sends HTTP v1 messages for one batch. The batch mints one access token, and the token is not kept after it."""

    def __init__(
        self,
        *,
        project_id: str,
        account: ServiceAccount,
        http: httpx.AsyncClient,
        clock: Callable[[], float] = time,
    ) -> None:
        self._project_id = project_id
        self._account = account
        self._http = http
        self._clock = clock
        self._access_token: str | None = None

    def _assertion(self) -> str:
        now = int(self._clock())
        claims = {
            "iss": self._account.client_email,
            "scope": FCM_SCOPE,
            "aud": self._account.token_uri,
            "iat": now,
            "exp": now + ASSERTION_LIFETIME_SECONDS,
        }
        try:
            return jwt.encode(claims, self._account.private_key, algorithm="RS256")
        except (jwt.PyJWTError, ValueError, TypeError) as exc:
            raise PushNotConfiguredError("The Firebase service account key is not valid.") from exc

    async def _bearer(self) -> str:
        if self._access_token is None:
            self._access_token = await self._exchange()
        return self._access_token

    async def _exchange(self) -> str:
        try:
            response = await self._http.post(
                self._account.token_uri,
                data={"grant_type": JWT_BEARER_GRANT, "assertion": self._assertion()},
            )
        except httpx.HTTPError as exc:
            raise PushUnavailableError("The Firebase token service could not be reached.") from exc
        if response.status_code != 200:
            raise PushUnavailableError("Firebase refused the server's service account.")
        try:
            token = response.json().get("access_token")
        except (ValueError, AttributeError) as exc:
            raise PushUnavailableError("The Firebase token service sent an unreadable reply.") from exc
        if not isinstance(token, str) or not token:
            raise PushUnavailableError("The Firebase token service sent no access token.")
        return token

    async def send(self, push_token: str, *, title: str, body: str, data: dict[str, str]) -> FcmOutcome:
        bearer = await self._bearer()
        message = {"token": push_token, "notification": {"title": title, "body": body}, "data": data}
        try:
            response = await self._http.post(
                FCM_SEND_URL.format(project_id=self._project_id),
                headers={"Authorization": f"Bearer {bearer}"},
                json={"message": message},
            )
        except httpx.HTTPError:
            logger.warning("A push could not be sent: the push service was unreachable")
            return FcmOutcome.FAILED
        if response.status_code == 200:
            return FcmOutcome.DELIVERED
        if _is_invalid_token(response):
            return FcmOutcome.INVALID_TOKEN
        logger.warning("The push service refused a push with status %s", response.status_code)
        return FcmOutcome.FAILED


def _require_configured() -> None:
    if not push_configured():
        raise PushNotConfiguredError("Push notifications are not configured on this server.")


async def _send_to_devices(
    db: AsyncSession,
    devices: list[Device],
    *,
    title: str,
    body: str,
    data: dict[str, str],
) -> PushSummary:
    if not devices:
        return PushSummary()
    _require_configured()
    account = load_service_account(settings.FCM_SERVICE_ACCOUNT_FILE)
    delivered = removed = failed = 0
    async with httpx.AsyncClient(transport=HTTP_TRANSPORT, timeout=REQUEST_TIMEOUT_SECONDS) as http:
        client = FcmClient(project_id=settings.FCM_PROJECT_ID, account=account, http=http)
        for device in devices:
            try:
                push_token = get_secret_box().open(device.sealed_token)["push_token"]
            except (SecretBoxError, KeyError, ValueError):
                logger.error("A stored push token could not be opened; the device is skipped")
                failed += 1
                continue
            outcome = await client.send(push_token, title=title, body=body, data=data)
            if outcome is FcmOutcome.DELIVERED:
                delivered += 1
            elif outcome is FcmOutcome.INVALID_TOKEN:
                await db.delete(device)
                removed += 1
            else:
                failed += 1
    return PushSummary(delivered=delivered, removed=removed, failed=failed)


async def register_device(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    user_id: UUID,
    push_token: str,
    platform: str,
) -> tuple[Device, bool]:
    """Register a push token for a user. Returns the device and whether it was newly created.

    A token that is already registered moves to this user, because the same phone can change hands.
    """
    now = utc_now()
    token_hash = hash_push_token(push_token)
    device = (await db.execute(select(Device).where(Device.token_hash == token_hash))).scalar_one_or_none()
    created = device is None
    if device is None:
        device = Device(
            id=uuid4(),
            tenant_id=tenant_id,
            user_id=user_id,
            platform=platform,
            token_hash=token_hash,
            sealed_token=get_secret_box().seal({"push_token": push_token}),
            created_at=now,
            last_seen_at=now,
        )
        db.add(device)
    else:
        device.tenant_id = tenant_id
        device.user_id = user_id
        device.platform = platform
        device.last_seen_at = now
    await db.flush()
    return device, created


async def remove_device(db: AsyncSession, *, user_id: UUID, device_id: UUID) -> bool:
    """Delete one of the user's own devices. Returns False when no such device belongs to them."""
    device = (
        await db.execute(select(Device).where(Device.id == device_id, Device.user_id == user_id))
    ).scalar_one_or_none()
    if device is None:
        return False
    await db.delete(device)
    return True


async def push_to_user(
    db: AsyncSession,
    *,
    user_id: UUID,
    title: str,
    body: str,
    data: dict[str, str],
) -> PushSummary:
    """Push to every device the user has registered. The caller commits, so removed devices are dropped."""
    _require_configured()
    devices = (await db.execute(select(Device).where(Device.user_id == user_id))).scalars().all()
    return await _send_to_devices(db, list(devices), title=title, body=body, data=data)


async def push_to_tenant(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    title: str,
    body: str,
    data: dict[str, str],
) -> PushSummary:
    """Push to every device registered in a workspace. The caller commits, so removed devices are dropped."""
    _require_configured()
    devices = (await db.execute(select(Device).where(Device.tenant_id == tenant_id))).scalars().all()
    return await _send_to_devices(db, list(devices), title=title, body=body, data=data)


async def notify_new_message(db: AsyncSession, *, tenant_id: UUID, conversation_id: UUID) -> None:
    """Tell the workspace's devices that a contact wrote in. Best effort: a push must never fail the webhook
    that already stored the message, so every failure is logged and swallowed here."""
    if not push_configured():
        return
    try:
        summary = await push_to_tenant(
            db,
            tenant_id=tenant_id,
            title="New message",
            body="A contact wrote to your workspace.",
            data={"type": "inbound_message", "conversation_id": str(conversation_id)},
        )
        await db.commit()
        logger.info("Inbound message push: delivered=%s removed=%s failed=%s", summary.delivered, summary.removed, summary.failed)
    except Exception:
        # A notification failure is logged and must not fail the webhook that stored the message.
        await db.rollback()
        logger.exception("Inbound message push could not be completed")
