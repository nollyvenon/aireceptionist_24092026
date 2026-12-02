"""Services use the workspace's own credentials, scoped to that workspace."""

import asyncio
from uuid import UUID

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.security.secret_box import SecretBox
from app.services.provider_credentials import load_provider_credentials
from app.services.provider_errors import ProviderNotConfiguredError
from tests.support import TEST_DATABASE_URL, Seed, sync_engine

ASYNC_URL = TEST_DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)
OPENAI = {"api_key": "sk-" + "c" * 24}


def _load(tenant_id: UUID | str, provider: str) -> dict:
    workspace = UUID(str(tenant_id))

    async def run() -> dict:
        engine = create_async_engine(ASYNC_URL, poolclass=NullPool)
        try:
            async with AsyncSession(engine) as session:
                return await load_provider_credentials(session, workspace, provider)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _save(client: TestClient, owner: dict, provider: str, credentials: dict) -> None:
    response = client.put(
        f"/api/v1/providers/{provider}",
        json={"credentials": credentials},
        headers=Seed.headers(owner["access_token"]),
    )
    assert response.status_code == 200, response.text


def test_a_saved_key_is_loaded_for_its_own_workspace(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-wire")
    _save(client, owner, "openai", OPENAI)

    assert _load(owner["tenant_id"], "openai") == OPENAI


def test_one_workspace_never_loads_another_workspaces_key(client: TestClient, seed: Seed) -> None:
    first = seed.owner("acme-isolated")
    second = seed.owner("globex-isolated")
    _save(client, first, "openai", OPENAI)

    with pytest.raises(ProviderNotConfiguredError, match="OpenAI is not connected"):
        _load(second["tenant_id"], "openai")


def test_loading_a_provider_that_is_not_connected_is_refused(seed: Seed) -> None:
    owner = seed.owner("acme-empty")

    with pytest.raises(ProviderNotConfiguredError, match="Twilio is not connected"):
        _load(owner["tenant_id"], "twilio")


def test_secrets_that_cannot_be_decrypted_are_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-undecryptable")
    _save(client, owner, "openai", OPENAI)
    foreign_token = SecretBox(Fernet.generate_key().decode()).seal(OPENAI)
    with sync_engine.begin() as connection:
        connection.execute(
            text("UPDATE provider_connections SET encrypted_credentials = :token WHERE provider = 'openai'"),
            {"token": foreign_token},
        )

    with pytest.raises(ProviderNotConfiguredError, match="cannot be decrypted"):
        _load(owner["tenant_id"], "openai")
