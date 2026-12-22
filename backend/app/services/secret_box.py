"""Encryption for integration secrets at rest (Fernet / AES-128-CBC + HMAC-SHA256).

The key is read from INTEGRATION_ENCRYPTION_KEY, a Fernet key generated with
``Fernet.generate_key()``. When the key is missing or invalid, storing or reading a
secret raises SecretBoxNotConfiguredError instead of falling back to plaintext.
"""

import os

from cryptography.fernet import Fernet, InvalidToken


class SecretBoxNotConfiguredError(RuntimeError):
    """INTEGRATION_ENCRYPTION_KEY is missing or is not a valid Fernet key."""


class SecretDecryptionError(RuntimeError):
    """A stored secret could not be decrypted with the configured key."""


def _fernet() -> Fernet:
    key = os.getenv("INTEGRATION_ENCRYPTION_KEY", "").strip()
    if not key:
        raise SecretBoxNotConfiguredError(
            "Integration secrets cannot be stored: INTEGRATION_ENCRYPTION_KEY is not set"
        )
    try:
        return Fernet(key.encode("utf-8"))
    except (ValueError, TypeError) as exc:
        raise SecretBoxNotConfiguredError(
            "INTEGRATION_ENCRYPTION_KEY is not a valid Fernet key"
        ) from exc


def encrypt_secret(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise SecretDecryptionError(
            "Stored integration secret could not be decrypted with the current key"
        ) from exc


def mask_secret(plaintext: str) -> str:
    """Return a display-safe form that reveals only the last four characters."""
    if len(plaintext) <= 4:
        return "****"
    return "*" * (len(plaintext) - 4) + plaintext[-4:]
