"""Salesforce and HubSpot contact sync round trips against the recorded CRM contracts.

Each test connects, runs a first sync (one remote contact pulled in, one local contact pushed out), changes
the local contact and runs a second sync, then disconnects. The second sync must update the record it made
earlier. Creating it again would be a duplicate, and the contract would fail on the unexpected request.
"""

from datetime import timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.models.models import Contact, IntegrationExternalRef
from tests.integration_contracts import reset_transport, use_contract
from tests.integration_helpers import (
    connect_oauth,
    contact_row,
    create_contact,
    drain_jobs,
    headers_for,
    status_of,
)
from tests.support import Seed, rows, update_row, utc_now_naive


@pytest.fixture(autouse=True)
def _release_transport():
    yield
    reset_transport()


def _links(tenant_id: UUID, provider: str) -> list[IntegrationExternalRef]:
    return rows(
        IntegrationExternalRef,
        IntegrationExternalRef.tenant_id == tenant_id,
        IntegrationExternalRef.provider == provider,
    )


def _sync_contacts(client: TestClient, owner: dict, provider: str) -> None:
    queued = client.post(
        f"/api/v1/integrations/{provider}/sync", headers=headers_for(owner)
    )
    assert queued.status_code == 200, queued.text
    assert queued.json()["status"] == "queued"
    drain_jobs()


def _run_crm_round_trip(
    client: TestClient,
    seed: Seed,
    *,
    provider: str,
    slug: str,
    contract_name: str,
    expected_account: str,
    remote_id: str,
) -> None:
    owner = seed.owner(slug)
    contract = use_contract(contract_name)
    connect_oauth(client, owner, provider)
    connected = status_of(client, owner, provider)
    assert connected["status"] == "connected"
    assert connected["external_account"] == expected_account

    grace_id = create_contact(
        client,
        owner,
        first_name="Grace",
        last_name="Hopper",
        email="grace@example.test",
    )

    # First sync: the pull brings Ada in from the CRM, and the push creates Grace there.
    _sync_contacts(client, owner, provider)
    ada = rows(
        Contact,
        Contact.tenant_id == owner["tenant_id"],
        Contact.email == "ada@example.test",
    )
    assert len(ada) == 1
    assert ada[0].first_name == "Ada" and ada[0].last_name == "Lovelace"
    assert ada[0].source == provider
    grace_links = [
        link
        for link in _links(owner["tenant_id"], provider)
        if str(link.local_id) == grace_id
    ]
    assert [link.remote_id for link in grace_links] == [remote_id]
    assert status_of(client, owner, provider)["linked_records"] == 2

    # A local change after the first pass is pushed to the same remote record on the next pass.
    update_row(
        Contact,
        UUID(grace_id),
        phone="+15550199",
        updated_at=utc_now_naive() + timedelta(seconds=1),
    )
    _sync_contacts(client, owner, provider)

    assert contact_row(grace_id).phone == "+15550199"
    assert (
        len(
            rows(
                Contact,
                Contact.tenant_id == owner["tenant_id"],
                Contact.email == "grace@example.test",
            )
        )
        == 1
    )
    assert len(_links(owner["tenant_id"], provider)) == 2
    assert status_of(client, owner, provider)["status"] == "connected"

    disconnected = client.delete(
        f"/api/v1/integrations/{provider}", headers=headers_for(owner)
    )
    assert disconnected.status_code == 200, disconnected.text
    assert disconnected.json() == {
        "status": "disconnected",
        "revoked_at_provider": True,
    }
    assert _links(owner["tenant_id"], provider) == []
    contract.assert_complete()


def test_salesforce_round_trip_pulls_pushes_updates_without_duplicates_and_revokes(
    client: TestClient, seed: Seed
) -> None:
    _run_crm_round_trip(
        client,
        seed,
        provider="salesforce",
        slug="acme-salesforce",
        contract_name="salesforce",
        expected_account="crm.owner@example.test",
        remote_id="003RECORDED0002",
    )


def test_hubspot_round_trip_pulls_pushes_updates_without_duplicates_and_revokes(
    client: TestClient, seed: Seed
) -> None:
    _run_crm_round_trip(
        client,
        seed,
        provider="hubspot",
        slug="acme-hubspot",
        contract_name="hubspot",
        expected_account="HubSpot portal 4417",
        remote_id="502",
    )
