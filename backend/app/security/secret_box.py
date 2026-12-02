"""Encryption for provider secrets stored in the database.

Each saved set of credentials is one Fernet token (AES-128-CBC with an HMAC-SHA256
signature). The key comes from PROVIDER_ENCRYPTION_KEY, so a database dump alone does
not expose any provider account.
"""

import json
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.config import settings


class SecretBoxError(Exception):
    """Stored secrets cannot be opened with the configured PROVIDER_ENCRYPTION_KEY."""


class SecretBox:
    def __init__(self, key: str) -> None:
        self._fernet = Fernet(key.encode("ascii"))

    def seal(self, values: dict[str, str]) -> str:
        """Encrypt a set of credential values into one storable token."""
        token = self._fernet.encrypt(json.dumps(values, sort_keys=True).encode("utf-8"))
        return token.decode("ascii")

    def open(self, token: str) -> dict[str, str]:
        """Decrypt a token produced by seal(). Any tampering or wrong key raises SecretBoxError."""
        try:
            plain = self._fernet.decrypt(token.encode("ascii"))
        except (InvalidToken, ValueError) as exc:
            raise SecretBoxError(
                "Stored secrets cannot be opened with the current PROVIDER_ENCRYPTION_KEY."
            ) from exc
        return json.loads(plain.decode("utf-8"))


@lru_cache(maxsize=4)
def _box_for(key: str) -> SecretBox:
    return SecretBox(key)


def get_secret_box() -> SecretBox:
    """The box for the configured key. Built once per key."""
    return _box_for(settings.PROVIDER_ENCRYPTION_KEY)
