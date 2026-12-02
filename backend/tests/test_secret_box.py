"""Provider secrets are sealed at rest and can only be opened with the configured key."""

import pytest
from cryptography.fernet import Fernet

from app.security.secret_box import SecretBox, SecretBoxError


def test_sealed_secrets_round_trip_and_never_appear_in_the_stored_token() -> None:
    box = SecretBox(Fernet.generate_key().decode())

    token = box.seal({"auth_token": "super-secret-value"})

    assert "super-secret-value" not in token
    assert box.open(token) == {"auth_token": "super-secret-value"}


def test_a_token_sealed_with_another_key_cannot_be_opened() -> None:
    token = SecretBox(Fernet.generate_key().decode()).seal({"api_key": "value"})

    with pytest.raises(SecretBoxError, match="PROVIDER_ENCRYPTION_KEY"):
        SecretBox(Fernet.generate_key().decode()).open(token)


@pytest.mark.parametrize("garbage", ["not-a-token", "tökén", ""])
def test_malformed_tokens_are_rejected(garbage: str) -> None:
    box = SecretBox(Fernet.generate_key().decode())

    with pytest.raises(SecretBoxError):
        box.open(garbage)
