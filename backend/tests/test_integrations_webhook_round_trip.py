"""Signed outbound webhook round trips, with a partner endpoint that verifies every signature.

The partner endpoint is an in-test receiver. It checks each delivery with the reference verifier that
receivers are documented to copy, so a signing or header regression fails here.
"""

import time
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.services.clock import utc_now
from app.services.integrations.transport import override_transport
from app.services.integrations.webhooks import (
    DELIVERY_HEADER,
    EVENT_HEADER,
    SIGNATURE_HEADER,
    verify_signature,
)
from tests.integration_contracts import reset_transport
from tests.integration_helpers import create_contact, drain_jobs, headers_for
from tests.support import Seed

PARTNER_URL = "https://hooks.partner.example.test/voicedesk"
PUBLIC_ADDRESS = "93.184.216.34"


class PartnerEndpoint:
    """Records every delivery it receives and answers with the next scripted status (200 once the script ends)."""

    def __init__(self, statuses: list[int]) -> None:
        self.statuses = list(statuses)
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        status = self.statuses.pop(0) if self.statuses else 200
        return httpx.Response(status, json={"received": True})

    def install(self) -> None:
        override_transport(
            httpx.MockTransport(self.handle), resolver=lambda host: [PUBLIC_ADDRESS]
        )


@pytest.fixture(autouse=True)
def _release_transport():
    yield
    reset_transport()


def _verifies(request: httpx.Request, secret: str) -> bool:
    return verify_signature(
        secret, request.headers[SIGNATURE_HEADER], request.content, now=int(time.time())
    )


def _create_endpoint(client: TestClient, owner: dict, events: list[str]) -> dict:
    response = client.post(
        "/api/v1/integrations/outbound-webhooks",
        json={"name": "Zapier", "url": PARTNER_URL, "events": events},
        headers=headers_for(owner),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _deliveries(client: TestClient, owner: dict, endpoint_id: str) -> list[dict]:
    response = client.get(
        f"/api/v1/integrations/outbound-webhooks/{endpoint_id}/deliveries",
        headers=headers_for(owner),
    )
    assert response.status_code == 200, response.text
    return response.json()["items"]


def test_outbound_webhook_round_trip_retries_signs_pings_rotates_and_deletes(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-partner-webhooks")
    partner = PartnerEndpoint(
        statuses=[503, 200]
    )  # the first attempt fails transiently, the retry succeeds
    partner.install()

    endpoint = _create_endpoint(client, owner, ["contact.created"])
    assert endpoint["url_host"] == "hooks.partner.example.test"
    assert endpoint["signing_secret"].startswith("whsec_")
    secret = endpoint["signing_secret"]

    create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    drain_jobs()  # attempt 1 returns 503 and is rescheduled with backoff
    drain_jobs(now=utc_now() + timedelta(hours=1))  # attempt 2 succeeds

    assert len(partner.requests) == 2
    failed_attempt, delivered = partner.requests
    assert failed_attempt.headers[EVENT_HEADER] == "contact.created"
    assert _verifies(delivered, secret)
    assert delivered.headers[EVENT_HEADER] == "contact.created"
    assert delivered.headers[DELIVERY_HEADER]
    assert b'"type":"contact.created"' in delivered.content

    history = _deliveries(client, owner, endpoint["id"])
    assert [
        (item["event_type"], item["status"], item["response_status"])
        for item in history
    ] == [("contact.created", "delivered", 200)]
    assert history[0]["attempts"] == 2

    pinged = client.post(
        f"/api/v1/integrations/outbound-webhooks/{endpoint['id']}/test",
        headers=headers_for(owner),
    )
    assert pinged.status_code == 200, pinged.text
    drain_jobs()
    assert len(partner.requests) == 3
    assert partner.requests[2].headers[EVENT_HEADER] == "integrations.test"
    assert _verifies(partner.requests[2], secret)

    rotated = client.post(
        f"/api/v1/integrations/outbound-webhooks/{endpoint['id']}/rotate-secret",
        headers=headers_for(owner),
    )
    assert rotated.status_code == 200, rotated.text
    new_secret = rotated.json()["signing_secret"]
    assert new_secret != secret and new_secret.startswith("whsec_")

    create_contact(client, owner, first_name="Grace", last_name="Hopper")
    drain_jobs()
    after_rotation = partner.requests[3]
    assert _verifies(after_rotation, new_secret)
    assert not _verifies(after_rotation, secret)

    deleted = client.delete(
        f"/api/v1/integrations/outbound-webhooks/{endpoint['id']}",
        headers=headers_for(owner),
    )
    assert deleted.status_code == 200, deleted.text
    listing = client.get(
        "/api/v1/integrations/outbound-webhooks", headers=headers_for(owner)
    ).json()
    assert listing["items"] == []


def test_outbound_webhook_refused_with_a_client_error_is_dead_lettered_without_retry(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-partner-dead")
    partner = PartnerEndpoint(statuses=[400])
    partner.install()
    endpoint = _create_endpoint(client, owner, ["contact.created"])

    create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    drain_jobs()
    drain_jobs(now=utc_now() + timedelta(days=1))

    assert len(partner.requests) == 1
    history = _deliveries(client, owner, endpoint["id"])
    assert history[0]["status"] == "dead"
    assert history[0]["response_status"] == 400
    assert history[0]["attempts"] == 1
