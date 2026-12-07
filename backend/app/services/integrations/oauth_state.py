"""Signed, expiring OAuth state. It binds a provider redirect to the workspace and user that started it.

The state is `base64url(claims).base64url(HMAC-SHA256(claims))`. The key is derived from SECRET_KEY
with a fixed purpose label, so a signature made for another purpose never verifies here. Claims
expire after STATE_TTL_SECONDS. Provider authorization codes are single use, so a replayed state
cannot complete a second connection.
"""

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from app.config import settings

STATE_TTL_SECONDS = 600
_PURPOSE = b"voicedesk.integrations.oauth-state.v1"


class InvalidOAuthStateError(ValueError):
    """The state is malformed, tampered with, expired, or issued for another provider."""


@dataclass(frozen=True)
class OAuthState:
    tenant_id: UUID
    user_id: UUID
    provider: str


def _key() -> bytes:
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"), _PURPOSE, hashlib.sha256
    ).digest()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(body: str) -> str:
    return _b64(hmac.new(_key(), body.encode("ascii"), hashlib.sha256).digest())


def _epoch(moment: datetime) -> int:
    return int(moment.replace(tzinfo=timezone.utc).timestamp())


def issue_state(*, tenant_id: UUID, user_id: UUID, provider: str, now: datetime) -> str:
    claims = {
        "t": str(tenant_id),
        "u": str(user_id),
        "p": provider,
        "n": secrets.token_urlsafe(12),
        "e": _epoch(now) + STATE_TTL_SECONDS,
    }
    body = _b64(
        json.dumps(claims, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    return f"{body}.{_sign(body)}"


def verify_state(
    state: str, *, now: datetime, provider: str | None = None
) -> OAuthState:
    """Check the signature and expiry. When `provider` is given, the state must have been issued for it."""
    if state.count(".") != 1:
        raise InvalidOAuthStateError("malformed state")
    body, signature = state.split(".")
    if not hmac.compare_digest(_sign(body), signature):
        raise InvalidOAuthStateError("bad signature")
    try:
        claims = json.loads(_unb64(body).decode("utf-8"))
        tenant_id = UUID(claims["t"])
        user_id = UUID(claims["u"])
        issued_for = str(claims["p"])
        expires_at = int(claims["e"])
    except (ValueError, KeyError, TypeError) as exc:
        raise InvalidOAuthStateError("malformed claims") from exc
    if provider is not None and issued_for != provider:
        raise InvalidOAuthStateError("state was issued for another provider")
    if _epoch(now) >= expires_at:
        raise InvalidOAuthStateError("state has expired")
    return OAuthState(tenant_id=tenant_id, user_id=user_id, provider=issued_for)
