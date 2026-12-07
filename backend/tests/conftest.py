"""Shared test configuration.

The suite runs against a real PostgreSQL database, the same engine used in
production. TEST_DATABASE_URL must point at a disposable database. The schema
is created by running the Alembic migrations once per session, so the
migrations are exercised by every run. Tables are truncated before each test.

Reusable helpers (Seed, TEST_PASSWORD, sync_engine) live in tests/support.py.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Iterator

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "")

if not TEST_DATABASE_URL:
    raise RuntimeError(
        "TEST_DATABASE_URL must be set to a disposable PostgreSQL database, "
        "for example postgresql://user:password@localhost:5432/voicedesk_test"
    )

# Settings are read when app.config is imported, so the environment is set first.
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-with-at-least-32-characters")
os.environ.setdefault("ALLOWED_HOSTS", '["voicedesk.ai", "*.voicedesk.ai"]')
os.environ.setdefault("PUBLIC_BASE_URL", "https://voice.voicedesk.test")
# Rate limits are switched off for the suite; tests that exercise them turn them back on.
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")
# CRM modules are enabled for the suite; the feature-gate tests switch them off.
os.environ.setdefault("CRM_MODULE_ENABLED", "true")
# Messaging is enabled for the suite; the feature-gate tests switch it off.
os.environ.setdefault("MESSAGING_MODULE_ENABLED", "true")
# Integrations are enabled for the suite; the feature-gate tests switch them off.
os.environ.setdefault("INTEGRATIONS_MODULE_ENABLED", "true")
# Every provider OAuth app is a fixed test app, so the recorded contracts match the token requests exactly.
# These are forced rather than defaulted, so a developer's real provider credentials never reach the suite.
os.environ["GOOGLE_OAUTH_CLIENT_ID"] = "test-google-client"
os.environ["GOOGLE_OAUTH_CLIENT_SECRET"] = "test-google-secret"
os.environ["MICROSOFT_OAUTH_CLIENT_ID"] = "test-microsoft-client"
os.environ["MICROSOFT_OAUTH_CLIENT_SECRET"] = "test-microsoft-secret"
os.environ["SALESFORCE_OAUTH_CLIENT_ID"] = "test-salesforce-client"
os.environ["SALESFORCE_OAUTH_CLIENT_SECRET"] = "test-salesforce-secret"
os.environ["HUBSPOT_OAUTH_CLIENT_ID"] = "test-hubspot-client"
os.environ["HUBSPOT_OAUTH_CLIENT_SECRET"] = "test-hubspot-secret"
# Workflow automation is enabled for the suite; the feature-gate tests switch it off.
os.environ.setdefault("AUTOMATIONS_MODULE_ENABLED", "true")
# The AI copilot is enabled for the suite; the copilot gate tests switch it off.
os.environ.setdefault("COPILOT_MODULE_ENABLED", "true")
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("PROVIDER_ENCRYPTION_KEY", Fernet.generate_key().decode())

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from tests.support import TEST_BASE_URL, Seed, sync_engine  # noqa: E402
from tests.copilot_support import openai_api  # noqa: E402,F401 - OpenAI transport fixture for copilot tests

# NullPool: every request opens its own connection, so the connection is never
# shared between the event loops TestClient creates per request.
async_test_engine = create_async_engine(
    TEST_DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1),
    poolclass=NullPool,
)
_test_session_factory = async_sessionmaker(
    async_test_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
)


async def _override_get_db() -> Iterator[AsyncSession]:
    async with _test_session_factory() as session:
        yield session


app.dependency_overrides[get_db] = _override_get_db
# The lifespan checks and disposes app.state.engine, so it gets the same non-pooling engine.
app.state.engine = async_test_engine


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    """Build the schema from the Alembic migrations, exactly as deployment does."""
    env = {**os.environ, "DATABASE_URL": TEST_DATABASE_URL}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        check=True,
    )


@pytest.fixture(autouse=True)
def clean_database(migrated_database: None) -> Iterator[None]:
    """Start every test from an empty set of application tables.

    Rows are deleted child-first inside one transaction rather than truncated. TRUNCATE
    rewrites and fsyncs every table file, which took about 8 seconds per test on the
    Docker volume used for testing. The schema has no sequences, so DELETE leaves
    nothing behind that TRUNCATE ... RESTART IDENTITY would have reset.
    synchronous_commit is off for this test-only transaction, so the commit does not wait on disk.
    """
    with sync_engine.begin() as connection:
        connection.execute(text("SET LOCAL synchronous_commit = off"))
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())
    yield


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app, base_url=TEST_BASE_URL) as test_client:
        yield test_client


@pytest.fixture
def seed(client: TestClient) -> Seed:
    return Seed(client)


@pytest.fixture
def channel(monkeypatch):
    """A recording messaging channel. Every outbound message in the test goes here instead of a provider."""
    from app.services import messaging
    from tests.messaging_fakes import RecordingChannel

    fake = RecordingChannel()

    async def build(db, tenant_id, channel_name):
        return fake

    monkeypatch.setattr(messaging, "build_channel", build)
    return fake
