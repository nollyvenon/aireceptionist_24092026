import asyncio
import logging

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.main import app
from tests.support import TEST_BASE_URL, Seed


def test_health_reports_status_version_and_environment(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "version": settings.APP_VERSION,
        "environment": settings.ENVIRONMENT,
    }


def test_root_describes_the_api_entry_points(client: TestClient) -> None:
    response = client.get("/")

    assert response.json() == {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs": "/api/docs",
        "api": "/api/v1",
    }


def test_unhandled_errors_return_a_generic_500_and_log_the_detail(
    monkeypatch, seed: Seed, caplog
) -> None:
    owner = seed.owner("acme-unhandled")

    def explode(*args, **kwargs):
        raise RuntimeError("connection string postgresql://secret@db leaked")

    monkeypatch.setattr("app.security.security.load_active_user", explode)
    caplog.set_level(logging.ERROR, logger="app.main")
    with TestClient(app, base_url=TEST_BASE_URL, raise_server_exceptions=False) as client:
        response = client.get("/api/v1/auth/me", headers=Seed.headers(owner["access_token"]))

    # The client gets a generic message; the full detail goes to the server log only.
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    assert "secret" not in response.text
    assert "Unhandled error on GET /api/v1/auth/me" in caplog.text


def test_requests_for_untrusted_host_names_are_rejected(client: TestClient) -> None:
    response = client.get("/health", headers={"Host": "attacker.example.com"})

    assert response.status_code == 400


def test_cors_answers_configured_origins_only(client: TestClient) -> None:
    allowed = client.options(
        "/api/v1/auth/me",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"},
    )
    denied = client.options(
        "/api/v1/auth/me",
        headers={"Origin": "https://attacker.example.com", "Access-Control-Request-Method": "GET"},
    )

    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert "access-control-allow-origin" not in denied.headers


def test_get_db_yields_a_session_and_closes_it_afterwards() -> None:
    async def consume() -> None:
        generator = get_db()
        session = await generator.__anext__()
        assert isinstance(session, AsyncSession)
        await generator.aclose()

    asyncio.run(consume())
