import time
from uuid import uuid4

import jwt
from fastapi.testclient import TestClient

from app.config import settings
from tests.support import TEST_PASSWORD, Seed

OTHER_SIGNING_KEY = "a-different-signing-key-that-is-long-enough-for-hs256-tokens"


def _signed(claims: dict, key: str = settings.SECRET_KEY) -> str:
    now = int(time.time())
    return jwt.encode({"iat": now, "exp": now + 300, **claims}, key, algorithm=settings.ALGORITHM)


def test_register_rejects_a_workspace_slug_that_is_taken(client: TestClient, seed: Seed) -> None:
    seed.owner("acme-slug")

    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "second@example.com",
            "password": TEST_PASSWORD,
            "first_name": "Second",
            "last_name": "Owner",
            "tenant_name": "Acme again",
            "tenant_slug": "acme-slug",
        },
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Tenant slug already taken"}


def test_unknown_email_and_wrong_password_get_the_same_response(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-login-unknown")

    unknown = client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": TEST_PASSWORD})
    wrong = client.post("/api/v1/auth/login", json={"email": owner["email"], "password": "WrongPassword123"})

    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json() == {"detail": "Invalid email or password"}


def test_deactivated_user_cannot_log_in(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-login-inactive")
    email = seed.member(owner["tenant_id"], "receptionist", "acme-login-inactive")
    seed.set_user_active_by_email(email, False)

    response = client.post("/api/v1/auth/login", json={"email": email, "password": TEST_PASSWORD})

    assert response.status_code == 403
    assert response.json() == {"detail": "Account is inactive"}


def test_users_of_a_suspended_workspace_cannot_log_in(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-login-suspended")
    seed.set_tenant_active(owner["tenant_id"], False)

    response = client.post("/api/v1/auth/login", json={"email": owner["email"], "password": TEST_PASSWORD})

    assert response.status_code == 403
    assert response.json() == {"detail": "Account is inactive"}


def test_refresh_fails_once_the_user_is_deactivated(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-refresh-off")
    login = client.post("/api/v1/auth/login", json={"email": owner["email"], "password": TEST_PASSWORD})
    refresh_token = login.json()["refresh_token"]
    seed.set_user_active_by_email(owner["email"], False)

    response = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})

    assert response.status_code == 401


def test_non_bearer_authorization_schemes_are_rejected(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-basic-auth")

    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Basic {owner['access_token']}"})

    assert response.status_code == 401


def test_token_with_a_non_uuid_subject_is_rejected(client: TestClient, seed: Seed) -> None:
    token = _signed({"sub": "not-a-uuid", "type": "access"})

    response = client.get("/api/v1/auth/me", headers=Seed.headers(token))

    assert response.status_code == 401


def test_token_for_a_user_that_no_longer_exists_is_rejected(client: TestClient, seed: Seed) -> None:
    token = _signed({"sub": str(uuid4()), "type": "access"})

    response = client.get("/api/v1/auth/me", headers=Seed.headers(token))

    assert response.status_code == 401


def test_token_with_a_non_string_subject_is_rejected(client: TestClient, seed: Seed) -> None:
    token = _signed({"sub": 12345, "type": "access"})

    response = client.get("/api/v1/auth/me", headers=Seed.headers(token))

    assert response.status_code == 401


def test_token_signed_with_another_key_is_rejected(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-forged-token")
    forged = _signed({"sub": str(owner["user_id"]), "type": "access"}, key=OTHER_SIGNING_KEY)

    response = client.get("/api/v1/auth/me", headers=Seed.headers(forged))

    assert response.status_code == 401
    assert response.json() == {"detail": "Could not validate credentials"}
