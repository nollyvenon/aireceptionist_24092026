"""Route-level tests for the integrations API.

The provider conversations are covered by the round-trip modules. These tests cover the branches the API takes
around them: the feature gate and role checks, every refusal the consent callback can make, the errors a
connection action reports, and the outbound webhook endpoint rules. Provider calls are answered by serve_routes
with only what each route needs. Any other provider call fails the test.
"""

import time
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.models.models import (
    IntegrationConnection,
    IntegrationStatusEnum,
    OutboundWebhookEndpoint,
    RoleEnum,
    User,
)
from app.services.clock import utc_now
from app.services.integrations.oauth_state import issue_state
from app.services.integrations.webhooks import SIGNATURE_HEADER, verify_signature
from tests.integration_contracts import reset_transport
from tests.integration_helpers import (
    TEST_AUTH_CODE,
    connect_oauth,
    connection_row,
    create_contact,
    drain_jobs,
    expire_access_token,
    headers_for,
    resolve_publicly,
    serve_routes,
    status_of,
)
from tests.support import Seed, update_row
from tests.test_integrations_webhook_round_trip import PARTNER_URL, PartnerEndpoint

API = "/api/v1/integrations"
SLACK_WEBHOOK = (
    "https://hooks.slack.com/services/T000RECORDED/B000RECORDED/recordedtoken"
)
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE = "https://oauth2.googleapis.com/revoke"
GOOGLE_USERINFO = "https://openidconnect.googleapis.com/v1/userinfo"
MICROSOFT_TOKEN = f"https://login.microsoftonline.com/{settings.MICROSOFT_OAUTH_TENANT}/oauth2/v2.0/token"
GRAPH_ME = "https://graph.microsoft.com/v1.0/me"
HUBSPOT_TOKEN = "https://api.hubapi.com/oauth/v1/token"
HUBSPOT_ACCOUNT = "https://api.hubapi.com/account-info/v3/details"
TOKENS = {
    "access_token": "recorded-access",
    "refresh_token": "recorded-refresh",
    "expires_in": 3600,
}


@pytest.fixture(autouse=True)
def _release_transport():
    resolve_publicly()
    yield
    reset_transport()


def _google_routes() -> dict:
    return {
        ("POST", GOOGLE_TOKEN): (200, TOKENS),
        ("GET", GOOGLE_USERINFO): (200, {"email": "calendar@example.test"}),
    }


def _outlook_routes() -> dict:
    return {
        ("POST", MICROSOFT_TOKEN): (200, TOKENS),
        ("GET", GRAPH_ME): (200, {"mail": "calendar@example.test"}),
    }


def _hubspot_routes() -> dict:
    return {
        ("POST", HUBSPOT_TOKEN): (200, TOKENS),
        ("GET", HUBSPOT_ACCOUNT): (200, {"portalId": 4417}),
    }


def _state_for(client: TestClient, owner: dict, provider: str) -> str:
    started = client.post(f"{API}/{provider}/oauth/start", headers=headers_for(owner))
    assert started.status_code == 200, started.text
    return parse_qs(urlsplit(started.json()["authorization_url"]).query)["state"][0]


def _callback(client: TestClient, **params: str) -> dict[str, str]:
    """Deliver the provider's redirect with these query values. Returns the settings-page result."""
    response = client.get(
        f"{API}/oauth/callback", params=params, follow_redirects=False
    )
    assert response.status_code == 303, response.text
    query = urlsplit(response.headers["location"]).query
    return {
        key: values[0]
        for key, values in parse_qs(query, keep_blank_values=True).items()
    }


def test_every_route_answers_404_when_the_module_is_switched_off(
    client: TestClient, seed: Seed, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = seed.owner("acme-feature-off")
    monkeypatch.setattr(settings, "INTEGRATIONS_MODULE_ENABLED", False)

    listing = client.get(API, headers=headers_for(owner))
    started = client.post(
        f"{API}/google_calendar/oauth/start", headers=headers_for(owner)
    )

    assert listing.status_code == 404
    assert started.status_code == 404


def test_only_owners_and_managers_manage_integrations(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-roles")
    receptionist = seed.member(owner["tenant_id"], RoleEnum.RECEPTIONIST, "acme-roles")
    headers = {"Authorization": f"Bearer {seed.login(receptionist)}"}

    assert client.get(API, headers=headers).status_code == 403
    assert client.get(f"{API}/outbound-webhooks", headers=headers).status_code == 403


def test_listing_names_every_integration_and_whether_its_platform_app_is_set_up(
    client: TestClient, seed: Seed, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = seed.owner("acme-listing")
    monkeypatch.setattr(settings, "HUBSPOT_OAUTH_CLIENT_SECRET", "")

    listing = client.get(API, headers=headers_for(owner))

    assert listing.status_code == 200, listing.text
    items = {item["provider"]: item for item in listing.json()["items"]}
    assert set(items) == {
        "google_calendar",
        "outlook_calendar",
        "slack",
        "teams",
        "salesforce",
        "hubspot",
    }
    assert items["hubspot"]["available"] is False
    assert items["google_calendar"]["available"] is True
    assert items["slack"]["available"] is True
    assert {item["status"] for item in items.values()} == {"not_connected"}


def test_the_event_catalogue_lists_what_can_be_subscribed_to(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-events")

    listed = client.get(f"{API}/events", headers=headers_for(owner))

    assert listed.status_code == 200, listed.text
    assert "appointment.created" in listed.json()["items"]


def test_unknown_and_mismatched_providers_are_refused(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-mismatch")
    headers = headers_for(owner)

    assert client.post(f"{API}/nope/oauth/start", headers=headers).status_code == 404
    assert client.post(f"{API}/slack/oauth/start", headers=headers).status_code == 400
    assert (
        client.put(
            f"{API}/hubspot/webhook-url",
            json={"webhook_url": SLACK_WEBHOOK},
            headers=headers,
        ).status_code
        == 400
    )
    assert client.post(f"{API}/slack/sync", headers=headers).status_code == 400
    assert client.post(f"{API}/nope/test", headers=headers).status_code == 404
    assert client.delete(f"{API}/nope", headers=headers).status_code == 404


def test_starting_oauth_reports_an_unconfigured_platform_app(
    client: TestClient, seed: Seed, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = seed.owner("acme-unconfigured")
    monkeypatch.setattr(settings, "HUBSPOT_OAUTH_CLIENT_SECRET", "")

    started = client.post(f"{API}/hubspot/oauth/start", headers=headers_for(owner))

    assert started.status_code == 503
    assert "not configured" in started.json()["detail"]


def test_starting_oauth_reports_a_missing_public_address(
    client: TestClient, seed: Seed, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = seed.owner("acme-no-public")
    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", None)

    started = client.post(f"{API}/hubspot/oauth/start", headers=headers_for(owner))

    assert started.status_code == 503
    assert "PUBLIC_BASE_URL" in started.json()["detail"]


def test_a_second_booking_calendar_is_refused_until_the_first_is_disconnected(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-calendar-conflict")
    serve_routes(_google_routes())
    connect_oauth(client, owner, "google_calendar")

    refused = client.post(
        f"{API}/outlook_calendar/oauth/start", headers=headers_for(owner)
    )

    assert refused.status_code == 409
    assert "already the booking calendar" in refused.json()["detail"]


def test_callback_refuses_a_missing_tampered_or_foreign_state(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-state")
    state = _state_for(client, owner, "google_calendar")
    foreign_state = issue_state(
        tenant_id=owner["tenant_id"],
        user_id=owner["user_id"],
        provider="slack",
        now=utc_now(),
    )
    invalid = {"provider": "", "result": "error", "reason": "invalid_state"}

    assert _callback(client, code=TEST_AUTH_CODE) == invalid
    assert _callback(client, code=TEST_AUTH_CODE, state=state + "x") == invalid
    assert _callback(client, code=TEST_AUTH_CODE, state=foreign_state) == invalid


def test_callback_reports_a_denied_consent_and_a_missing_code(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-denied")
    state = _state_for(client, owner, "google_calendar")

    assert _callback(client, state=state, error="access_denied") == {
        "provider": "google_calendar",
        "result": "error",
        "reason": "denied",
    }
    assert _callback(client, state=state) == {
        "provider": "google_calendar",
        "result": "error",
        "reason": "missing_code",
    }


def test_callback_refuses_a_user_whose_rights_changed_before_the_redirect(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-rights")
    state = _state_for(client, owner, "google_calendar")
    not_allowed = {
        "provider": "google_calendar",
        "result": "error",
        "reason": "not_allowed",
    }

    update_row(User, owner["user_id"], role=RoleEnum.RECEPTIONIST)
    assert _callback(client, code=TEST_AUTH_CODE, state=state) == not_allowed

    update_row(User, owner["user_id"], role=RoleEnum.TENANT_OWNER)
    seed.set_user_active_by_email(owner["email"], False)
    assert _callback(client, code=TEST_AUTH_CODE, state=state) == not_allowed

    assert connection_row(owner["tenant_id"], "google_calendar") is None


def test_callback_reports_a_failed_code_exchange(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-exchange")
    state = _state_for(client, owner, "google_calendar")
    serve_routes({("POST", GOOGLE_TOKEN): (400, {"error": "invalid_grant"})})

    result = _callback(client, code=TEST_AUTH_CODE, state=state)

    assert result == {
        "provider": "google_calendar",
        "result": "error",
        "reason": "exchange_failed",
    }
    assert connection_row(owner["tenant_id"], "google_calendar") is None


def test_callback_refuses_a_second_calendar_connected_while_consent_was_pending(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-calendar-race")
    serve_routes({**_google_routes(), **_outlook_routes()})
    outlook_state = _state_for(client, owner, "outlook_calendar")
    connect_oauth(client, owner, "google_calendar")

    result = _callback(client, code=TEST_AUTH_CODE, state=outlook_state)

    assert result == {
        "provider": "outlook_calendar",
        "result": "error",
        "reason": "other_calendar_connected",
    }
    assert connection_row(owner["tenant_id"], "outlook_calendar") is None


def test_notification_urls_must_be_https_and_belong_to_their_provider(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-notify-url")
    headers = headers_for(owner)

    plain = client.put(
        f"{API}/slack/webhook-url",
        json={"webhook_url": "http://hooks.slack.com/services/T0/B0/x"},
        headers=headers,
    )
    other_host = client.put(
        f"{API}/slack/webhook-url",
        json={"webhook_url": "https://example.com/services/T0/B0/x"},
        headers=headers,
    )

    assert plain.status_code == 422
    assert other_host.status_code == 422
    assert "hooks.slack.com" in other_host.json()["detail"]


def test_notification_events_change_only_a_connected_channel(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-notify-events")
    headers = headers_for(owner)
    path = f"{API}/slack/settings"

    missing = client.patch(
        path, json={"events": ["appointment.created"]}, headers=headers
    )
    assert missing.status_code == 409
    assert "Connect" in missing.json()["detail"]

    saved = client.put(
        f"{API}/slack/webhook-url", json={"webhook_url": SLACK_WEBHOOK}, headers=headers
    )
    assert saved.status_code == 200, saved.text

    unknown = client.patch(path, json={"events": ["not.an.event"]}, headers=headers)
    assert unknown.status_code == 422

    changed = client.patch(
        path,
        json={"events": ["contact.created", "appointment.created"]},
        headers=headers,
    )
    assert changed.status_code == 200, changed.text
    assert sorted(changed.json()["events"]) == [
        "appointment.created",
        "contact.created",
    ]

    not_a_channel = client.patch(
        f"{API}/hubspot/settings",
        json={"events": ["appointment.created"]},
        headers=headers,
    )
    assert not_a_channel.status_code == 400


def test_the_test_action_checks_the_saved_account_and_reports_each_failure(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-test-action")
    headers = headers_for(owner)
    path = f"{API}/google_calendar/test"

    missing = client.post(path, headers=headers)
    assert missing.status_code == 409
    assert "before testing it" in missing.json()["detail"]

    serve_routes(_google_routes())
    connect_oauth(client, owner, "google_calendar")
    checked = client.post(path, headers=headers)
    assert checked.status_code == 200, checked.text
    assert checked.json() == {
        "status": "connected",
        "message": "Connected as calendar@example.test.",
        "delivery_id": None,
    }

    serve_routes({("GET", GOOGLE_USERINFO): (500, None)})
    failed = client.post(path, headers=headers)
    assert failed.json()["status"] == "failed"
    assert "500" in failed.json()["message"]

    connection = connection_row(owner["tenant_id"], "google_calendar")
    expire_access_token(connection.id)
    serve_routes({("POST", GOOGLE_TOKEN): (400, {"error": "invalid_grant"})})
    revoked = client.post(path, headers=headers)
    assert revoked.json()["status"] == "needs_reauth"
    assert "Connect again" in revoked.json()["message"]
    assert status_of(client, owner, "google_calendar")["status"] == "needs_reauth"

    blocked = client.post(path, headers=headers)
    assert blocked.json()["status"] == "failed"


def test_contact_sync_needs_a_connected_crm_and_is_not_queued_twice(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-sync-guard")
    headers = headers_for(owner)
    path = f"{API}/hubspot/sync"

    missing = client.post(path, headers=headers)
    assert missing.status_code == 409
    assert "before syncing contacts" in missing.json()["detail"]

    serve_routes(_hubspot_routes())
    connect_oauth(client, owner, "hubspot")
    queued = client.post(path, headers=headers)
    assert queued.status_code == 200, queued.text
    assert queued.json()["status"] == "queued"

    duplicate = client.post(path, headers=headers)
    assert duplicate.status_code == 409
    assert "already queued or running" in duplicate.json()["detail"]

    connection = connection_row(owner["tenant_id"], "hubspot")
    update_row(
        IntegrationConnection, connection.id, status=IntegrationStatusEnum.NEEDS_REAUTH
    )
    needs_reauth = client.post(path, headers=headers)
    assert needs_reauth.status_code == 409
    assert "before syncing contacts" in needs_reauth.json()["detail"]


def test_disconnect_reports_whether_the_grant_was_revoked_at_the_provider(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-disconnect")
    headers = headers_for(owner)

    missing = client.delete(f"{API}/slack", headers=headers)
    assert missing.status_code == 404
    assert "not connected" in missing.json()["detail"]

    serve_routes({**_google_routes(), ("POST", GOOGLE_REVOKE): (500, None)})
    connect_oauth(client, owner, "google_calendar")
    unrevoked = client.delete(f"{API}/google_calendar", headers=headers)
    assert unrevoked.json() == {"status": "disconnected", "revoked_at_provider": False}
    assert connection_row(owner["tenant_id"], "google_calendar") is None

    serve_routes({**_google_routes(), ("POST", GOOGLE_REVOKE): (200, {})})
    connect_oauth(client, owner, "google_calendar")
    revoked = client.delete(f"{API}/google_calendar", headers=headers)
    assert revoked.json() == {"status": "disconnected", "revoked_at_provider": True}

    serve_routes(_outlook_routes())
    connect_oauth(client, owner, "outlook_calendar")
    outlook = client.delete(f"{API}/outlook_calendar", headers=headers)
    assert outlook.json() == {"status": "disconnected", "revoked_at_provider": False}

    client.put(
        f"{API}/slack/webhook-url", json={"webhook_url": SLACK_WEBHOOK}, headers=headers
    )
    slack = client.delete(f"{API}/slack", headers=headers)
    assert slack.json() == {"status": "disconnected", "revoked_at_provider": False}

    serve_routes(_google_routes())
    connect_oauth(client, owner, "google_calendar")
    connection = connection_row(owner["tenant_id"], "google_calendar")
    update_row(IntegrationConnection, connection.id, encrypted_secrets="not-sealed")
    unreadable = client.delete(f"{API}/google_calendar", headers=headers)
    assert unreadable.json() == {"status": "disconnected", "revoked_at_provider": False}


def test_endpoint_creation_refuses_plain_http_unknown_events_and_blank_names(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-webhook-validate")
    headers = headers_for(owner)
    base = f"{API}/outbound-webhooks"

    plain = client.post(
        base,
        json={
            "name": "Zapier",
            "url": "http://hooks.partner.example.test/voicedesk",
            "events": ["contact.created"],
        },
        headers=headers,
    )
    unknown = client.post(
        base,
        json={"name": "Zapier", "url": PARTNER_URL, "events": ["bogus.event"]},
        headers=headers,
    )
    blank = client.post(
        base,
        json={"name": "   ", "url": PARTNER_URL, "events": ["contact.created"]},
        headers=headers,
    )

    assert [plain.status_code, unknown.status_code, blank.status_code] == [
        422,
        422,
        422,
    ]
    assert "https" in plain.json()["detail"]
    assert client.get(base, headers=headers).json()["items"] == []


def test_endpoint_updates_keep_the_signing_secret_and_refuse_bad_urls(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-webhook-update")
    headers = headers_for(owner)
    partner = PartnerEndpoint(statuses=[])
    partner.install()
    created = client.post(
        f"{API}/outbound-webhooks",
        json={"name": "Zapier", "url": PARTNER_URL, "events": ["contact.created"]},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    endpoint_id = created.json()["id"]
    secret = created.json()["signing_secret"]
    path = f"{API}/outbound-webhooks/{endpoint_id}"

    renamed = client.patch(
        path,
        json={
            "name": "  Zapier Prod  ",
            "events": ["contact.created", "appointment.created"],
            "is_active": False,
        },
        headers=headers,
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Zapier Prod"
    assert renamed.json()["is_active"] is False
    assert sorted(renamed.json()["events"]) == [
        "appointment.created",
        "contact.created",
    ]

    bad_url = client.patch(
        path,
        json={"url": "http://hooks.partner.example.test/voicedesk"},
        headers=headers,
    )
    assert bad_url.status_code == 422

    moved = client.patch(
        path,
        json={"url": "https://hooks.partner.example.test/v2", "is_active": True},
        headers=headers,
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["url_host"] == "hooks.partner.example.test"

    assert client.post(f"{path}/test", headers=headers).status_code == 200
    drain_jobs()
    delivered = partner.requests[-1]
    assert str(delivered.url) == "https://hooks.partner.example.test/v2"
    assert verify_signature(
        secret,
        delivered.headers[SIGNATURE_HEADER],
        delivered.content,
        now=int(time.time()),
    )

    update_row(
        OutboundWebhookEndpoint, UUID(endpoint_id), encrypted_secrets="not-sealed"
    )
    unreadable_move = client.patch(
        path, json={"url": "https://hooks.partner.example.test/v3"}, headers=headers
    )
    assert unreadable_move.status_code == 409
    unreadable_rotate = client.post(f"{path}/rotate-secret", headers=headers)
    assert unreadable_rotate.status_code == 409


def test_endpoint_actions_refuse_endpoints_that_belong_to_another_workspace(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-webhook-own")
    other = seed.owner("acme-webhook-foreign")
    base = f"{API}/outbound-webhooks"
    body = {"name": "Own", "url": PARTNER_URL, "events": ["contact.created"]}
    own = client.post(base, json=body, headers=headers_for(owner))
    foreign = client.post(base, json=body, headers=headers_for(other))
    assert own.status_code == 201, own.text
    assert foreign.status_code == 201, foreign.text
    foreign_path = f"{base}/{foreign.json()['id']}"
    headers = headers_for(owner)

    responses = [
        client.patch(foreign_path, json={"name": "Renamed"}, headers=headers),
        client.post(f"{foreign_path}/rotate-secret", headers=headers),
        client.post(f"{foreign_path}/test", headers=headers),
        client.get(f"{foreign_path}/deliveries", headers=headers),
        client.delete(foreign_path, headers=headers),
    ]

    assert [response.status_code for response in responses] == [404] * 5
    assert {response.json()["detail"] for response in responses} == {
        "Webhook endpoint not found"
    }
    listed = client.get(base, headers=headers).json()["items"]
    assert [item["id"] for item in listed] == [own.json()["id"]]


def test_deliveries_list_newest_first_and_respect_the_limit(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-deliveries")
    headers = headers_for(owner)
    partner = PartnerEndpoint(statuses=[])
    partner.install()
    created = client.post(
        f"{API}/outbound-webhooks",
        json={"name": "Zapier", "url": PARTNER_URL, "events": ["contact.created"]},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    path = f"{API}/outbound-webhooks/{created.json()['id']}/deliveries"

    empty = client.get(path, headers=headers)
    assert empty.status_code == 200, empty.text
    assert empty.json()["items"] == []

    create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    drain_jobs()
    create_contact(client, owner, first_name="Grace", last_name="Hopper")
    drain_jobs()

    everything = client.get(path, headers=headers).json()["items"]
    assert len(everything) == 2
    assert {item["event_type"] for item in everything} == {"contact.created"}
    assert {item["status"] for item in everything} == {"delivered"}

    limited = client.get(f"{path}?limit=1", headers=headers).json()["items"]
    assert [item["id"] for item in limited] == [everything[0]["id"]]
    assert client.get(f"{path}?limit=0", headers=headers).status_code == 422
    assert client.get(f"{path}?limit=101", headers=headers).status_code == 422
