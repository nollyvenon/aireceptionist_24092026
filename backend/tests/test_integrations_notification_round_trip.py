"""Slack and Microsoft Teams round trips against the recorded notification contracts.

A channel is connected with its incoming webhook URL, tested with a ping, and then receives only the
events it subscribed to. The contract fails the test if any other message is sent.
"""

import pytest
from fastapi.testclient import TestClient

from tests.integration_contracts import reset_transport, use_contract
from tests.integration_helpers import (
    book,
    create_contact,
    drain_jobs,
    headers_for,
    status_of,
)
from tests.support import Seed

SLACK_WEBHOOK = (
    "https://hooks.slack.com/services/T000RECORDED/B000RECORDED/recordedtoken"
)
TEAMS_WEBHOOK = "https://prod-00.westus.logic.azure.com/workflows/recorded/triggers/manual/paths/invoke"


@pytest.fixture(autouse=True)
def _release_transport():
    yield
    reset_transport()


def test_slack_round_trip_tests_the_channel_and_posts_only_subscribed_events(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-slack")
    contract = use_contract("slack")

    saved = client.put(
        "/api/v1/integrations/slack/webhook-url",
        json={"webhook_url": SLACK_WEBHOOK},
        headers=headers_for(owner),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["status"] == "connected"
    assert saved.json()["external_account"] == "hooks.slack.com"
    assert saved.json()["events"] == ["appointment.requested", "appointment.created"]

    tested = client.post("/api/v1/integrations/slack/test", headers=headers_for(owner))
    assert tested.status_code == 200, tested.text
    assert tested.json()["status"] == "queued"
    drain_jobs()

    contact_id = create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    book(
        client,
        owner,
        contact_id,
        start="2027-01-12T09:00:00",
        end="2027-01-12T10:00:00",
    )
    drain_jobs()

    # contact.created is not one of the channel's events, so creating a contact sends nothing to Slack.
    create_contact(client, owner, first_name="Grace", last_name="Hopper")
    drain_jobs()

    assert status_of(client, owner, "slack")["status"] == "connected"
    contract.assert_complete()


def test_teams_round_trip_tests_the_channel_and_posts_an_adaptive_card(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-teams")
    contract = use_contract("teams")

    saved = client.put(
        "/api/v1/integrations/teams/webhook-url",
        json={"webhook_url": TEAMS_WEBHOOK},
        headers=headers_for(owner),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["external_account"] == "prod-00.westus.logic.azure.com"

    tested = client.post("/api/v1/integrations/teams/test", headers=headers_for(owner))
    assert tested.json()["status"] == "queued"
    drain_jobs()

    contact_id = create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    book(
        client,
        owner,
        contact_id,
        start="2027-01-12T09:00:00",
        end="2027-01-12T10:00:00",
    )
    drain_jobs()

    contract.assert_complete()
