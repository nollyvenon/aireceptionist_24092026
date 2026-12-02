"""Database connections across application lifecycles.

TestClient runs the application lifespan on its own event loop. A connection
pooled on one event loop cannot be used on another, so a lifespan must not leave
pooled connections behind for the next loop to pick up. In production there is a
single loop, so this guards the test harness and any future multi-loop setup.
"""

import gc
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine

from app.main import app
from tests.support import TEST_BASE_URL


def test_nested_lifespans_leave_no_warnings_or_unretrieved_errors(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)

    with TestClient(app, base_url=TEST_BASE_URL) as outer:
        assert outer.get("/health").status_code == 200
        with TestClient(app, base_url=TEST_BASE_URL) as inner:
            assert inner.get("/health").status_code == 200

    # Connections left for the garbage collector report their errors only when collected.
    gc.collect()

    problems = [
        record.getMessage() for record in caplog.records if record.levelno >= logging.WARNING
    ]
    assert problems == []


def test_startup_logs_a_warning_and_keeps_serving_when_the_database_is_unreachable(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # Port 1 refuses connections, so the startup check fails without touching a real database.
    unreachable = create_async_engine(
        "postgresql+asyncpg://voicedesk:unused@127.0.0.1:1/voicedesk",
        connect_args={"timeout": 2},
    )
    monkeypatch.setattr(app.state, "engine", unreachable)
    caplog.set_level(logging.WARNING, logger="app.main")

    with TestClient(app, base_url=TEST_BASE_URL) as client:
        assert client.get("/health").status_code == 200

    assert any(
        "Database connection check failed at startup" in record.getMessage()
        for record in caplog.records
    )
