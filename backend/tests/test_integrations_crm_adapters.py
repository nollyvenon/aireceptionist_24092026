"""Unit tests for the Salesforce and HubSpot contact adapters' handling of provider responses.

Each adapter is called directly against a scripted provider transport. The error branches for malformed provider
responses and the paging cursors run here, without a sync pass around them.
"""

import asyncio
import json
from datetime import datetime

import httpx
import pytest

from app.services.integrations.crm_adapters import (
    ContactFields,
    HubSpotAdapter,
    SalesforceAdapter,
    parse_utc,
)
from app.services.integrations.transport import IntegrationError, override_transport
from tests.integration_contracts import reset_transport

PUBLIC_ADDRESS = "93.184.216.34"
INSTANCE = "https://acme.my.salesforce.test"
SALESFORCE_QUERY = f"{INSTANCE}/services/data/v62.0/query"
SALESFORCE_NEXT_PAGE = "/services/data/v62.0/query/01gRECORDED-2000"


@pytest.fixture(autouse=True)
def _release_transport():
    yield
    reset_transport()


def _serve(handler) -> None:
    override_transport(
        httpx.MockTransport(handler), resolver=lambda host: [PUBLIC_ADDRESS]
    )


def _run(awaitable):
    return asyncio.run(awaitable)


def _fields() -> ContactFields:
    return ContactFields(
        email="ada@example.test",
        first_name="Ada",
        last_name="Lovelace",
        phone=None,
        job_title=None,
    )


def _salesforce_record(record_id: str, email: str) -> dict:
    return {
        "Id": record_id,
        "Email": email,
        "FirstName": "Ada",
        "LastName": "Lovelace",
        "LastModifiedDate": "2026-11-01T10:00:00.000+0000",
    }


def test_a_timestamp_without_a_zone_is_read_as_utc_and_offsets_are_converted() -> None:
    assert parse_utc("2026-11-01T10:00:00") == datetime(2026, 11, 1, 10, 0, 0)
    assert parse_utc("2026-11-01T12:00:00+0200") == datetime(2026, 11, 1, 10, 0, 0)


def test_a_salesforce_record_without_a_modification_time_is_refused() -> None:
    _serve(
        lambda request: httpx.Response(
            200,
            json={
                "done": True,
                "records": [{"Id": "003A", "Email": "ada@example.test"}],
            },
        )
    )

    with pytest.raises(IntegrationError, match="without a modification time"):
        _run(
            SalesforceAdapter("token", INSTANCE).modified_since(
                datetime(2026, 1, 1), None
            )
        )


def test_a_salesforce_create_that_returns_no_id_is_refused() -> None:
    _serve(lambda request: httpx.Response(201, json={"success": True}))

    with pytest.raises(IntegrationError, match="did not return an ID"):
        _run(SalesforceAdapter("token", INSTANCE).create(_fields()))


def test_salesforce_pages_follow_the_next_records_url_until_done() -> None:
    requested: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request)
        if "q" in request.url.params:
            return httpx.Response(
                200,
                json={
                    "done": False,
                    "nextRecordsUrl": SALESFORCE_NEXT_PAGE,
                    "records": [_salesforce_record("003A", "ada@example.test")],
                },
            )
        return httpx.Response(
            200,
            json={
                "done": True,
                "records": [_salesforce_record("003B", "grace@example.test")],
            },
        )

    _serve(handler)
    adapter = SalesforceAdapter("token", INSTANCE)

    first, cursor = _run(adapter.modified_since(datetime(2026, 1, 1), None))
    second, next_cursor = _run(adapter.modified_since(datetime(2026, 1, 1), cursor))

    assert [contact.remote_id for contact in first] == ["003A"]
    assert cursor == SALESFORCE_NEXT_PAGE
    assert [contact.remote_id for contact in second] == ["003B"]
    assert next_cursor is None
    assert str(requested[1].url) == f"{INSTANCE}{SALESFORCE_NEXT_PAGE}"


def test_a_hubspot_record_without_a_modification_time_is_refused() -> None:
    _serve(
        lambda request: httpx.Response(
            200,
            json={
                "results": [{"id": "502", "properties": {"email": "ada@example.test"}}]
            },
        )
    )

    with pytest.raises(IntegrationError, match="without a modification time"):
        _run(HubSpotAdapter("token").modified_since(datetime(2026, 1, 1), None))


def test_a_hubspot_create_that_returns_no_id_is_refused() -> None:
    _serve(lambda request: httpx.Response(201, json={}))

    with pytest.raises(IntegrationError, match="did not return an ID"):
        _run(HubSpotAdapter("token").create(_fields()))


def test_hubspot_pages_resume_from_the_paging_cursor_and_fall_back_to_updated_at() -> (
    None
):
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        if "after" in body:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "602",
                            "updatedAt": "2026-11-02T10:00:00.000Z",
                            "properties": {"email": "grace@example.test"},
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "601",
                        "properties": {
                            "email": "ada@example.test",
                            "lastmodifieddate": "2026-11-01T10:00:00.000Z",
                        },
                    }
                ],
                "paging": {"next": {"after": "601"}},
            },
        )

    _serve(handler)
    adapter = HubSpotAdapter("token")

    first, cursor = _run(adapter.modified_since(datetime(2026, 1, 1), None))
    second, next_cursor = _run(adapter.modified_since(datetime(2026, 1, 1), cursor))

    assert [contact.remote_id for contact in first] == ["601"]
    assert cursor == "601"
    assert [contact.remote_id for contact in second] == ["602"]
    assert second[0].modified_at == datetime(2026, 11, 2, 10, 0, 0)
    assert next_cursor is None
    assert bodies[1]["after"] == "601"
