"""Clients receive generic errors. Internal details stay in server logs."""

from fastapi.testclient import TestClient
import pytest

from tests.support import TEST_PASSWORD


def test_registration_failure_does_not_expose_internal_details(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret_detail = "postgresql://svc:hunter2@db.internal.example/prod"

    def failing_hash(_password: str) -> str:
        raise RuntimeError(f"connection failed for {secret_detail}")

    monkeypatch.setattr("app.api.v1.auth.hash_password", failing_hash)

    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "new@example.com",
            "password": TEST_PASSWORD,
            "first_name": "New",
            "last_name": "User",
            "tenant_name": "New Co",
            "tenant_slug": "new-co",
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Registration failed. Please try again."
    assert "hunter2" not in response.text
    assert "db.internal" not in response.text
