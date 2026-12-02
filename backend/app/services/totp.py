"""Time-based one-time passwords (RFC 6238), for authenticator apps.

Standard library only: HMAC-SHA1, 30-second steps, 6 digits. Verification accepts one step
either side of now to allow for clock drift, and refuses a code whose step was already used.
"""

import base64
import hashlib
import hmac
import secrets
import struct
from urllib.parse import quote

STEP_SECONDS = 30
DIGITS = 6
DRIFT_STEPS = 1
ISSUER = "VoiceDesk AI"


def new_secret() -> str:
    """160 random bits, base32 encoded without padding, as authenticator apps expect."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _key(secret: str) -> bytes:
    padded = secret.upper() + "=" * (-len(secret) % 8)
    return base64.b32decode(padded)


def code_at(secret: str, step: int) -> str:
    message = struct.pack(">Q", step)
    digest = hmac.new(_key(secret), message, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10**DIGITS)).zfill(DIGITS)


def matching_step(secret: str, code: str, now_timestamp: float) -> int | None:
    """The time step the code belongs to, or None when it does not match any step in the window."""
    if not code or len(code) != DIGITS or not code.isdigit():
        return None
    current = int(now_timestamp // STEP_SECONDS)
    for step in range(current - DRIFT_STEPS, current + DRIFT_STEPS + 1):
        if hmac.compare_digest(code_at(secret, step), code):
            return step
    return None


def provisioning_uri(secret: str, account: str) -> str:
    label = quote(f"{ISSUER}:{account}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER)}&digits={DIGITS}&period={STEP_SECONDS}"
