"""Access and refresh tokens must be distinct and must not be interchangeable."""

from fastapi.testclient import TestClient
import jwt

from app.config import settings
from tests.support import Seed


def _claims(token: str) -> dict:
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])


def test_access_token_carries_access_type(seed: Seed) -> None:
    owner = seed.owner("acme")

    assert _claims(owner["access_token"])["type"] == "access"


def test_refresh_token_carries_refresh_type(seed: Seed) -> None:
    owner = seed.owner("acme")

    assert _claims(owner["refresh_token"])["type"] == "refresh"


def test_refresh_token_cannot_authenticate_api_requests(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme")

    response = client.get(
        "/api/v1/auth/me",
        headers=Seed.headers(owner["refresh_token"]),
    )

    assert response.status_code == 401


def test_refresh_endpoint_exchanges_refresh_token_for_new_access_token(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme")

    response = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": owner["refresh_token"]},
    )

    assert response.status_code == 200
    new_access = response.json()["access_token"]
    assert _claims(new_access)["type"] == "access"
    assert client.get("/api/v1/auth/me", headers=Seed.headers(new_access)).status_code == 200


def test_refresh_endpoint_rejects_access_token(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme")

    response = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": owner["access_token"]},
    )

    assert response.status_code == 401


def test_refresh_endpoint_rejects_garbage_token(client: TestClient) -> None:
    response = client.post("/api/v1/auth/refresh", json={"refresh_token": "not-a-jwt"})

    assert response.status_code == 401
