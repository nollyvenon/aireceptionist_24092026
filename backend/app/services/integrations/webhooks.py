"""Outbound webhook endpoints: URL checks, request signing, and the reference verifier.

Each delivery is signed. The header is `X-VoiceDesk-Signature: t=<unix seconds>,v1=<hex>`, where the
hex value is HMAC-SHA256 with the endpoint's signing secret over the bytes `<t>.<raw body>`. A
receiver recomputes the HMAC over the exact body it received and rejects a timestamp outside its
tolerance window, which stops a captured request from being replayed later. verify_signature() is
the reference implementation receivers can copy.

An endpoint URL must be https and must name a public address. Private, loopback, link-local and
shared addresses are refused both when the URL is saved and again before each send, so a host that
later resolves to an internal address cannot be used to reach the internal network.
"""

import hashlib
import hmac
import ipaddress
import secrets
from urllib.parse import urlsplit

from app.services.integrations.transport import is_public_address, resolve_addresses

SIGNATURE_HEADER = "X-VoiceDesk-Signature"
EVENT_HEADER = "X-VoiceDesk-Event"
DELIVERY_HEADER = "X-VoiceDesk-Delivery"
SECRET_PREFIX = "whsec_"
SIGNATURE_TOLERANCE_SECONDS = 300
MAX_URL_LENGTH = 2048
BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".localdomain")


class EndpointUrlError(ValueError):
    """The URL cannot be used as a delivery destination. The message is safe to show the user."""


def new_signing_secret() -> str:
    return SECRET_PREFIX + secrets.token_urlsafe(32)


def validate_endpoint_url(url: str) -> tuple[str, str]:
    """Return (normalized URL, host) for a URL that is safe to deliver to, or raise EndpointUrlError."""
    candidate = url.strip()
    if not candidate or len(candidate) > MAX_URL_LENGTH:
        raise EndpointUrlError("Enter a URL of up to 2048 characters.")
    parts = urlsplit(candidate)
    if parts.scheme != "https":
        raise EndpointUrlError("The URL must start with https://.")
    if parts.username or parts.password:
        raise EndpointUrlError("The URL must not contain a username or password.")
    try:
        parts.port  # noqa: B018 - raises ValueError for a malformed port
    except ValueError as exc:
        raise EndpointUrlError("The URL has an invalid port.") from exc
    host = (parts.hostname or "").lower()
    if not host:
        raise EndpointUrlError("The URL must include a host name.")
    if host == "localhost" or host.endswith(BLOCKED_HOST_SUFFIXES):
        raise EndpointUrlError("The URL must point to a public host.")

    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        addresses = resolve_addresses(host)
        if not addresses:
            raise EndpointUrlError("The host name could not be resolved.") from None
    else:
        addresses = [str(literal)]

    if not all(is_public_address(address) for address in addresses):
        raise EndpointUrlError("The URL must point to a public address.")
    return candidate, host


def sign(secret: str, body: bytes, timestamp: int) -> str:
    """The value of the signature header for one body and timestamp."""
    message = f"{timestamp}.".encode("ascii") + body
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def verify_signature(
    secret: str,
    header: str,
    body: bytes,
    *,
    now: int,
    tolerance_seconds: int = SIGNATURE_TOLERANCE_SECONDS,
) -> bool:
    """True when the header is a valid signature of the body, made within the tolerance window."""
    fields = {}
    for item in header.split(","):
        name, sep, value = item.partition("=")
        if sep:
            fields[name.strip()] = value.strip()
    try:
        timestamp = int(fields["t"])
    except (KeyError, ValueError):
        return False
    if "v1" not in fields or abs(now - timestamp) > tolerance_seconds:
        return False
    expected = sign(secret, body, timestamp).rsplit("v1=", 1)[1]
    return hmac.compare_digest(expected, fields["v1"])
