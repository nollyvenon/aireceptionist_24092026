from fastapi.testclient import TestClient

from tests.support import TEST_PASSWORD


def _register_payload(email: str = "test@example.com") -> dict:
    return {
        "email": email,
        "password": TEST_PASSWORD,
        "first_name": "Test",
        "last_name": "User",
        "tenant_name": "Test Company",
        "tenant_slug": "test-company",
    }


def test_register_user_returns_token_pair(client: TestClient) -> None:
    response = client.post("/api/v1/auth/register", json=_register_payload())

    assert response.status_code == 200
    data = response.json()
    assert data["token_type"] == "bearer"
    assert data["access_token"]
    assert data["refresh_token"]


def test_register_rejects_duplicate_email(client: TestClient) -> None:
    client.post("/api/v1/auth/register", json=_register_payload())

    response = client.post(
        "/api/v1/auth/register",
        json={**_register_payload(), "tenant_slug": "another-company"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Email already registered"


def test_login_user_returns_tokens(client: TestClient) -> None:
    client.post("/api/v1/auth/register", json=_register_payload())

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "test@example.com", "password": TEST_PASSWORD},
    )

    assert response.status_code == 200
    assert "access_token" in response.json()


def test_login_rejects_wrong_password(client: TestClient) -> None:
    client.post("/api/v1/auth/register", json=_register_payload())

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "test@example.com", "password": "WrongPassword1"},
    )

    assert response.status_code == 401


def test_get_current_user_returns_profile(client: TestClient) -> None:
    token = client.post("/api/v1/auth/register", json=_register_payload()).json()[
        "access_token"
    ]

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["email"] == "test@example.com"
