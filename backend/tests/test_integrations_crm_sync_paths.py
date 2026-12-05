"""CRM contact sync paths the recorded contracts do not reach: matching by email, conflicts, remote records that
were deleted, and writes that are not sent.

A stateful stand-in for each CRM answers every request, so each path runs through the real HTTP sync endpoint and
the real job queue. The fake records every write, so a test can assert exactly what was sent and what was not.
"""

import json
from datetime import datetime, timedelta
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from app.models.models import Contact, IntegrationExternalRef
from app.services.integrations.connections import save_oauth_connection
from app.services.integrations.oauth_providers import TokenSet
from app.services.integrations.transport import override_transport
from tests.integration_contracts import reset_transport
from tests.integration_helpers import (
    contact_row,
    create_contact,
    drain_jobs,
    headers_for,
)
from tests.support import Seed, rows, run_db, update_row, utc_now_naive

API = "/api/v1/integrations"
PUBLIC_ADDRESS = "93.184.216.34"
HUBSPOT_SEARCH = "/crm/v3/objects/contacts/search"
HUBSPOT_CONTACTS = "/crm/v3/objects/contacts"
SALESFORCE_INSTANCE = "https://acme.my.salesforce.test"
SALESFORCE_BASE = "/services/data/v62.0"


class FakeCrm:
    """One CRM's contact API. `modified` answers the window pull, `by_email` answers the email lookup, and
    `missing_remote` lists records the CRM reports as deleted. Every create and update is recorded."""

    def __init__(self, provider: str) -> None:
        self.provider = provider
        self.modified: list[dict] = []
        self.by_email: dict[str, dict] = {}
        self.missing_remote: set[str] = set()
        self.created: list[dict] = []
        self.updated: list[str] = []
        self._next_id = 900

    def install(self) -> None:
        override_transport(
            httpx.MockTransport(self.handle), resolver=lambda host: [PUBLIC_ADDRESS]
        )

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.provider == "hubspot":
            return self._hubspot(request)
        return self._salesforce(request)

    def _new_id(self) -> str:
        self._next_id += 1
        return str(self._next_id)

    def _update(self, remote_id: str, ok_status: int) -> httpx.Response:
        if remote_id in self.missing_remote:
            return httpx.Response(404, json={"message": "The record does not exist."})
        self.updated.append(remote_id)
        return httpx.Response(ok_status, json={} if ok_status == 200 else None)

    def _hubspot(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST" and path == HUBSPOT_SEARCH:
            body = json.loads(request.content)
            condition = body["filterGroups"][0]["filters"][0]
            if condition["propertyName"] == "email":
                match = self.by_email.get(condition["value"])
                return httpx.Response(200, json={"results": [match] if match else []})
            return httpx.Response(200, json={"results": list(self.modified)})
        if request.method == "POST" and path == HUBSPOT_CONTACTS:
            self.created.append(json.loads(request.content))
            return httpx.Response(201, json={"id": self._new_id()})
        if request.method == "PATCH" and path.startswith(f"{HUBSPOT_CONTACTS}/"):
            return self._update(path.rsplit("/", 1)[1], 200)
        raise AssertionError(
            f"unexpected HubSpot request {request.method} {request.url}"
        )

    def _salesforce(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path == f"{SALESFORCE_BASE}/query":
            soql = request.url.params["q"]
            if "Email = " in soql:
                email = soql.split("Email = ", 1)[1].split(" LIMIT", 1)[0].strip("'")
                match = self.by_email.get(email)
                return httpx.Response(
                    200, json={"records": [match] if match else [], "done": True}
                )
            return httpx.Response(
                200, json={"records": list(self.modified), "done": True}
            )
        if request.method == "POST" and path == f"{SALESFORCE_BASE}/sobjects/Contact/":
            self.created.append(json.loads(request.content))
            return httpx.Response(201, json={"id": self._new_id(), "success": True})
        if request.method == "PATCH" and path.startswith(
            f"{SALESFORCE_BASE}/sobjects/Contact/"
        ):
            return self._update(path.rsplit("/", 1)[1], 204)
        raise AssertionError(
            f"unexpected Salesforce request {request.method} {request.url}"
        )


@pytest.fixture(autouse=True)
def _release_transport():
    yield
    reset_transport()


def _hubspot_contact(
    remote_id: str,
    modified: str,
    *,
    email: str | None = None,
    first: str | None = "Remote",
    last: str | None = "Person",
    phone: str | None = None,
    jobtitle: str | None = None,
) -> dict:
    properties: dict[str, str] = {"lastmodifieddate": modified}
    for key, value in (
        ("email", email),
        ("firstname", first),
        ("lastname", last),
        ("phone", phone),
        ("jobtitle", jobtitle),
    ):
        if value is not None:
            properties[key] = value
    return {"id": remote_id, "properties": properties}


def _connect(tenant_id: UUID, provider: str, instance_url: str | None = None) -> None:
    async def work(db):
        await save_oauth_connection(
            db,
            tenant_id=tenant_id,
            provider=provider,
            tokens=TokenSet(
                access_token="recorded-access",
                refresh_token="recorded-refresh",
                expires_at=utc_now_naive() + timedelta(hours=1),
                instance_url=instance_url,
            ),
            account="crm.owner@example.test",
            user_id=None,
        )
        await db.commit()

    run_db(work)


def _sync(client: TestClient, owner: dict, provider: str) -> None:
    queued = client.post(f"{API}/{provider}/sync", headers=headers_for(owner))
    assert queued.status_code == 200, queued.text
    drain_jobs()


def _links(
    tenant_id: UUID, provider: str, **conditions
) -> list[IntegrationExternalRef]:
    clauses = [
        IntegrationExternalRef.tenant_id == tenant_id,
        IntegrationExternalRef.provider == provider,
    ]
    if "remote_id" in conditions:
        clauses.append(IntegrationExternalRef.remote_id == conditions["remote_id"])
    if "local_id" in conditions:
        clauses.append(IntegrationExternalRef.local_id == conditions["local_id"])
    return rows(IntegrationExternalRef, *clauses)


def _contacts_with_email(tenant_id: UUID, email: str) -> list[Contact]:
    return [
        contact
        for contact in rows(Contact, Contact.tenant_id == tenant_id)
        if (contact.email or "").lower() == email.lower()
    ]


def test_a_newer_remote_record_refreshes_its_linked_contact_and_keeps_fields_it_does_not_send(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-crm-partial")
    crm = FakeCrm("hubspot")
    crm.install()
    _connect(owner["tenant_id"], "hubspot")
    ada_id = create_contact(
        client, owner, first_name="Ada", last_name="Lovelace", email="ada@example.test"
    )
    update_row(Contact, UUID(ada_id), updated_at=datetime(2026, 10, 1))

    crm.modified = [
        _hubspot_contact(
            "101",
            "2026-11-01T10:00:00.000Z",
            email="ada@example.test",
            first="Ada",
            last="Lovelace",
            phone="+15550999",
            jobtitle="Analyst",
        )
    ]
    _sync(client, owner, "hubspot")
    first_pass = contact_row(ada_id)
    assert first_pass.phone == "+15550999"
    assert first_pass.job_title == "Analyst"

    crm.modified = [
        _hubspot_contact(
            "101",
            "2026-11-05T10:00:00.000Z",
            email="ada@example.test",
            first="Augusta",
            last="Lovelace",
        )
    ]
    _sync(client, owner, "hubspot")

    refreshed = contact_row(ada_id)
    assert refreshed.first_name == "Augusta"
    assert refreshed.phone == "+15550999"
    assert refreshed.job_title == "Analyst"
    assert crm.updated == []


def test_a_remote_record_without_an_email_is_skipped(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-crm-no-email")
    crm = FakeCrm("hubspot")
    crm.install()
    _connect(owner["tenant_id"], "hubspot")
    crm.modified = [
        _hubspot_contact("401", "2026-11-01T10:00:00.000Z", first="Nameless")
    ]

    _sync(client, owner, "hubspot")

    assert rows(Contact, Contact.tenant_id == owner["tenant_id"]) == []
    assert _links(owner["tenant_id"], "hubspot") == []


def test_a_remote_record_is_linked_to_the_local_contact_with_the_same_email(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-crm-email-match")
    crm = FakeCrm("hubspot")
    crm.install()
    _connect(owner["tenant_id"], "hubspot")
    ada_id = create_contact(
        client, owner, first_name="Ada", last_name="Lovelace", email="ada@example.test"
    )
    update_row(Contact, UUID(ada_id), updated_at=datetime(2026, 10, 1))
    crm.modified = [
        _hubspot_contact(
            "101", "2026-11-01T10:00:00.000Z", email="ada@example.test", first="Ada"
        )
    ]

    _sync(client, owner, "hubspot")

    assert [
        contact.id
        for contact in _contacts_with_email(owner["tenant_id"], "ada@example.test")
    ] == [UUID(ada_id)]
    links = _links(owner["tenant_id"], "hubspot", remote_id="101")
    assert [link.local_id for link in links] == [UUID(ada_id)]


def test_a_second_remote_record_for_an_already_linked_contact_is_left_alone(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-crm-duplicate")
    crm = FakeCrm("hubspot")
    crm.install()
    _connect(owner["tenant_id"], "hubspot")
    grace_id = create_contact(
        client,
        owner,
        first_name="Grace",
        last_name="Hopper",
        email="grace@example.test",
    )
    update_row(Contact, UUID(grace_id), updated_at=datetime(2026, 10, 1))
    crm.modified = [
        _hubspot_contact(
            "201", "2026-11-01T10:00:00.000Z", email="grace@example.test", first="Grace"
        )
    ]
    _sync(client, owner, "hubspot")

    crm.modified.append(
        _hubspot_contact(
            "202", "2026-11-02T10:00:00.000Z", email="grace@example.test", first="Grace"
        )
    )
    _sync(client, owner, "hubspot")

    assert len(_contacts_with_email(owner["tenant_id"], "grace@example.test")) == 1
    assert [
        link.remote_id
        for link in _links(owner["tenant_id"], "hubspot", local_id=UUID(grace_id))
    ] == ["201"]
    assert _links(owner["tenant_id"], "hubspot", remote_id="202") == []


def test_a_link_pointing_at_another_workspaces_contact_is_dropped(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-crm-foreign-link")
    stranger_owner = seed.owner("acme-crm-stranger")
    crm = FakeCrm("hubspot")
    crm.install()
    _connect(owner["tenant_id"], "hubspot")
    crm.modified = [
        _hubspot_contact(
            "301", "2026-11-01T10:00:00.000Z", email="hal@example.test", first="Hal"
        )
    ]
    _sync(client, owner, "hubspot")
    link = _links(owner["tenant_id"], "hubspot", remote_id="301")[0]
    stranger_id = seed.contact(stranger_owner["tenant_id"], "Stranger")
    update_row(IntegrationExternalRef, link.id, local_id=stranger_id)

    _sync(client, owner, "hubspot")

    assert _links(owner["tenant_id"], "hubspot", remote_id="301") == []
    assert contact_row(str(stranger_id)).first_name == "Stranger"


def test_a_local_contact_without_an_email_is_not_pushed(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-crm-no-local-email")
    crm = FakeCrm("hubspot")
    crm.install()
    _connect(owner["tenant_id"], "hubspot")
    create_contact(client, owner, first_name="Phone", phone="+15550111")

    _sync(client, owner, "hubspot")

    assert crm.created == []
    assert _links(owner["tenant_id"], "hubspot") == []


def test_a_salesforce_contact_without_a_last_name_is_not_pushed(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-crm-salesforce-name")
    crm = FakeCrm("salesforce")
    crm.install()
    _connect(owner["tenant_id"], "salesforce", instance_url=SALESFORCE_INSTANCE)
    create_contact(client, owner, first_name="Ivy", email="ivy@example.test")
    create_contact(
        client, owner, first_name="Jo", last_name="Jones", email="jo@example.test"
    )

    _sync(client, owner, "salesforce")

    assert [body["Email"] for body in crm.created] == ["jo@example.test"]


def test_a_push_that_finds_the_contact_already_remote_updates_that_record(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-crm-existing-remote")
    crm = FakeCrm("hubspot")
    crm.install()
    crm.by_email["ivy@example.test"] = _hubspot_contact(
        "950", "2026-11-01T10:00:00.000Z", email="ivy@example.test", first="Ivy"
    )
    _connect(owner["tenant_id"], "hubspot")
    ivy_id = create_contact(
        client, owner, first_name="Ivy", last_name="Hart", email="ivy@example.test"
    )

    _sync(client, owner, "hubspot")

    assert crm.updated == ["950"]
    assert crm.created == []
    assert [
        link.remote_id
        for link in _links(owner["tenant_id"], "hubspot", local_id=UUID(ivy_id))
    ] == ["950"]


def test_a_remote_record_deleted_since_the_last_sync_is_recreated_and_relinked(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-crm-deleted-remote")
    crm = FakeCrm("hubspot")
    crm.install()
    _connect(owner["tenant_id"], "hubspot")
    grace_id = create_contact(
        client,
        owner,
        first_name="Grace",
        last_name="Hopper",
        email="grace@example.test",
    )
    _sync(client, owner, "hubspot")
    first_remote = _links(owner["tenant_id"], "hubspot", local_id=UUID(grace_id))[
        0
    ].remote_id

    update_row(
        Contact,
        UUID(grace_id),
        phone="+15550199",
        updated_at=utc_now_naive() + timedelta(seconds=1),
    )
    crm.missing_remote = {first_remote}
    _sync(client, owner, "hubspot")

    assert len(crm.created) == 2
    relinked = _links(owner["tenant_id"], "hubspot", local_id=UUID(grace_id))
    assert len(relinked) == 1
    assert relinked[0].remote_id != first_remote
