"""Password hashing uses the bcrypt library directly.

LEGACY_HASH was produced by the previous passlib-based implementation
(passlib 1.7.4, CryptContext(schemes=["bcrypt"])). Verifying it proves that users
who registered before the change can still sign in after it.
"""

import sys

import pytest
from fastapi.testclient import TestClient

from app.security.security import hash_password, verify_password
from tests.support import TEST_PASSWORD

LEGACY_HASH = "$2b$12$BaVTHe6n2LV1KzJbyRtEQeAQ/rMNbwUKnbPN1kjoXEuzoS/LLipMe"


def test_hash_password_produces_a_bcrypt_hash_that_verifies() -> None:
    hashed = hash_password(TEST_PASSWORD)

    assert hashed.startswith("$2b$")
    assert verify_password(TEST_PASSWORD, hashed) is True


def test_verify_password_accepts_hashes_stored_before_the_change() -> None:
    assert verify_password(TEST_PASSWORD, LEGACY_HASH) is True


def test_verify_password_rejects_a_wrong_password() -> None:
    assert verify_password("wrong-password", LEGACY_HASH) is False


def test_verify_password_returns_false_for_a_malformed_stored_hash() -> None:
    assert verify_password(TEST_PASSWORD, "not-a-bcrypt-hash") is False


def test_password_hashing_no_longer_depends_on_passlib() -> None:
    assert "passlib" not in sys.modules


def _register(client: TestClient, password: str, slug: str):
    return client.post(
        "/api/v1/auth/register",
        json={
            "email": f"owner@{slug}.example.com",
            "password": password,
            "first_name": "Olive",
            "last_name": "Owner",
            "tenant_name": f"{slug} Ltd",
            "tenant_slug": slug,
        },
    )


def test_registration_rejects_a_password_longer_than_bcrypt_uses(client: TestClient) -> None:
    # bcrypt ignores every byte after the 72nd, so a longer password would be stored
    # while only its first 72 bytes actually protect the account.
    response = _register(client, "Aa1" + "x" * 70, "too-long-ascii")

    assert response.status_code == 422


def test_registration_counts_password_length_in_bytes_not_characters(client: TestClient) -> None:
    # Each "é" is two bytes in UTF-8: 3 + 35 * 2 = 73 bytes, but only 38 characters.
    response = _register(client, "Aa1" + "é" * 35, "too-long-utf8")

    assert response.status_code == 422


def test_registration_accepts_a_password_of_exactly_72_bytes(client: TestClient) -> None:
    response = _register(client, "Aa1" + "x" * 69, "exactly-72")

    assert response.status_code == 200


@pytest.mark.parametrize(
    "password",
    ["nouppercase1", "NoDigitsHere"],
    ids=["missing-uppercase", "missing-digit"],
)
def test_registration_requires_an_uppercase_letter_and_a_digit(
    client: TestClient, password: str
) -> None:
    response = _register(client, password, "policy-check")

    assert response.status_code == 422
