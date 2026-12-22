"""Rate limiting middleware: requests above the limit receive HTTP 429."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.middleware.rate_limit import RateLimitMiddleware


def _app_with_limit(limit: int) -> FastAPI:
    app = FastAPI()
    app.add_middleware(RateLimitMiddleware, requests_per_minute=limit)

    @app.get("/ping")
    def ping():
        return {"ok": True}

    return app


def test_requests_within_limit_succeed():
    client = TestClient(_app_with_limit(3))
    statuses = [client.get("/ping").status_code for _ in range(3)]
    assert statuses == [200, 200, 200]


def test_request_over_limit_returns_429():
    client = TestClient(_app_with_limit(2))
    assert client.get("/ping").status_code == 200
    assert client.get("/ping").status_code == 200

    response = client.get("/ping")

    assert response.status_code == 429
    assert response.json() == {"detail": "Rate limit exceeded"}
