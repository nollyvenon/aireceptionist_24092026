"""Unit tests for the provider clients: OAuth endpoints and token handling, calendar bookings,
Slack and Teams notifications, and outbound webhook URLs and signatures.

Each provider call is answered by a small in-test transport, so every branch of the client code runs
without a network. The round-trip modules cover the same clients against recorded contracts.
"""

import asyncio
import json
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest

from app.config import settings
from app.services.call_lifecycle import PublicUrlNotConfiguredError
from app.services.integrations import calendar as calendar_api
from app.services.integrations import notifications, oauth_providers, webhooks
from app.services.integrations.calendar import BookingEvent, to_utc
from app.services.integrations.catalog import (
    EVENT_APPOINTMENT_CREATED,
    EVENT_APPOINTMENT_REQUESTED,
    EVENT_APPOINTMENT_UPDATED,
    EVENT_CONTACT_CREATED,
    TEST_EVENT,
)
from app.services.integrations.oauth_providers import (
    OAuthNotConfiguredError,
    UnsupportedOAuthProviderError,
    account_label,
    authorization_url,
    callback_url,
    exchange_code,
    oauth_app,
    refresh,
    revoke,
)
from app.services.integrations.transport import (
    AuthorizationRevokedError,
    IntegrationError,
    RemoteNotFoundError,
    override_transport,
)
from app.services.integrations.webhooks import EndpointUrlError, validate_endpoint_url
from tests.integration_helpers import serve_routes as serve


@pytest.fixture(autouse=True)
def _restore_transport():
    yield
    override_transport(None, None)


def run(coroutine):
    return asyncio.run(coroutine)


TOKEN_GOOGLE = "https://oauth2.googleapis.com/token"
REVOKE_GOOGLE = "https://oauth2.googleapis.com/revoke"
TOKEN_MS = "https://login.microsoftonline.com/common/oauth2/v2.0/token"
SF_TOKEN = "https://login.salesforce.com/services/oauth2/token"
SF_REVOKE = "https://login.salesforce.com/services/oauth2/revoke"
SF_INSTANCE = "https://voicedesk-test.my.salesforce.com"
HUBSPOT_TOKEN = "https://api.hubapi.com/oauth/v1/token"
HUBSPOT_REFRESH = "https://api.hubapi.com/oauth/v1/refresh-tokens/rt-1"


# ---------------------------------------------------------------- configuration and URLs


def test_an_unconfigured_provider_app_is_reported_by_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "GOOGLE_OAUTH_CLIENT_SECRET", "")
    with pytest.raises(
        OAuthNotConfiguredError, match="Google Calendar is not configured"
    ):
        oauth_app("google_calendar")


def test_a_non_oauth_provider_has_no_oauth_app() -> None:
    with pytest.raises(UnsupportedOAuthProviderError):
        oauth_app("slack")


def test_the_callback_url_is_the_public_base_plus_the_callback_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", "https://voice.example.test")
    assert (
        callback_url()
        == "https://voice.example.test/api/v1/integrations/oauth/callback"
    )


def test_the_callback_url_needs_a_public_base(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", "")
    with pytest.raises(PublicUrlNotConfiguredError):
        callback_url()


def test_google_consent_asks_for_offline_access_and_a_fresh_consent() -> None:
    query = parse_qs(urlsplit(authorization_url("google_calendar", "state-1")).query)
    assert (
        urlsplit(authorization_url("google_calendar", "state-1")).netloc
        == "accounts.google.com"
    )
    assert query["access_type"] == ["offline"]
    assert query["prompt"] == ["consent"]
    assert query["state"] == ["state-1"]
    assert query["client_id"] == ["test-google-client"]
    assert "calendar.events" in query["scope"][0]


def test_microsoft_consent_uses_the_configured_tenant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "MICROSOFT_OAUTH_TENANT", "contoso/example")
    url = authorization_url("outlook_calendar", "state-2")
    assert url.startswith(
        "https://login.microsoftonline.com/contoso%2Fexample/oauth2/v2.0/authorize?"
    )
    assert parse_qs(urlsplit(url).query)["response_mode"] == ["query"]


def test_salesforce_consent_and_token_use_the_login_host_without_a_trailing_slash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        settings, "SALESFORCE_LOGIN_URL", "https://test.salesforce.com/"
    )
    assert authorization_url("salesforce", "s").startswith(
        "https://test.salesforce.com/services/oauth2/authorize?"
    )
    assert (
        oauth_providers._token_url("salesforce")
        == "https://test.salesforce.com/services/oauth2/token"
    )


def test_hubspot_consent_requests_contact_scopes() -> None:
    url = authorization_url("hubspot", "state-3")
    assert url.startswith("https://app.hubspot.com/oauth/authorize?")
    assert "crm.objects.contacts.write" in parse_qs(urlsplit(url).query)["scope"][0]


# ---------------------------------------------------------------- token exchange and refresh


def test_exchanging_a_code_returns_tokens_and_the_refresh_token() -> None:
    serve(
        {
            ("POST", TOKEN_GOOGLE): (
                200,
                {"access_token": "a1", "refresh_token": "r1", "expires_in": 3599},
            )
        }
    )
    tokens = run(exchange_code("google_calendar", "code-1"))
    assert tokens.access_token == "a1" and tokens.refresh_token == "r1"
    assert tokens.expires_at > datetime.now(timezone.utc).replace(
        tzinfo=None
    ) + timedelta(minutes=50)


def test_an_exchange_without_a_refresh_token_is_refused() -> None:
    serve({("POST", TOKEN_GOOGLE): (200, {"access_token": "a1", "expires_in": 3599})})
    with pytest.raises(IntegrationError, match="did not issue a refresh token"):
        run(exchange_code("google_calendar", "code-1"))


def test_an_exchange_the_provider_rejects_is_an_unauthorized_error() -> None:
    serve({("POST", TOKEN_GOOGLE): (401, {"error": "invalid_grant"})})
    with pytest.raises(IntegrationError) as excinfo:
        run(exchange_code("google_calendar", "stale-code"))
    assert excinfo.value.status_code == 401 and excinfo.value.retryable is False


def test_an_exchange_that_fails_on_the_server_stays_retryable() -> None:
    serve({("POST", TOKEN_GOOGLE): (503, {})})
    with pytest.raises(IntegrationError) as excinfo:
        run(exchange_code("google_calendar", "code-1"))
    assert excinfo.value.retryable is True


def test_a_token_response_without_an_access_token_is_refused() -> None:
    serve({("POST", TOKEN_GOOGLE): (200, {"refresh_token": "r1", "expires_in": 3599})})
    with pytest.raises(IntegrationError, match="did not return an access token"):
        run(exchange_code("google_calendar", "code-1"))


def test_a_token_lifetime_that_is_not_a_number_is_refused() -> None:
    serve(
        {
            ("POST", TOKEN_GOOGLE): (
                200,
                {"access_token": "a", "refresh_token": "r", "expires_in": "soon"},
            )
        }
    )
    with pytest.raises(IntegrationError, match="unreadable token lifetime"):
        run(exchange_code("google_calendar", "code-1"))


def test_a_missing_token_lifetime_is_refused_for_google() -> None:
    serve({("POST", TOKEN_GOOGLE): (200, {"access_token": "a", "refresh_token": "r"})})
    with pytest.raises(IntegrationError, match="unreadable token lifetime"):
        run(exchange_code("google_calendar", "code-1"))


def test_salesforce_without_a_reported_lifetime_assumes_one_hour_and_keeps_the_instance() -> (
    None
):
    serve(
        {
            ("POST", SF_TOKEN): (
                200,
                {
                    "access_token": "00D",
                    "refresh_token": "5Aep",
                    "instance_url": SF_INSTANCE,
                },
            )
        }
    )
    tokens = run(exchange_code("salesforce", "code-1"))
    assert tokens.instance_url == SF_INSTANCE
    expected = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
        seconds=oauth_providers.SALESFORCE_ASSUMED_TOKEN_SECONDS
    )
    assert abs((tokens.expires_at - expected).total_seconds()) < 60


def test_a_refresh_that_omits_the_refresh_token_keeps_the_previous_one() -> None:
    serve(
        {("POST", TOKEN_GOOGLE): (200, {"access_token": "fresh", "expires_in": 3599})}
    )
    tokens = run(refresh("google_calendar", "old-refresh"))
    assert tokens.access_token == "fresh" and tokens.refresh_token == "old-refresh"


@pytest.mark.parametrize("status", [400, 401])
def test_a_refresh_the_provider_refuses_means_the_authorization_is_revoked(
    status: int,
) -> None:
    serve({("POST", TOKEN_GOOGLE): (status, {"error": "invalid_grant"})})
    with pytest.raises(AuthorizationRevokedError):
        run(refresh("google_calendar", "dead-refresh"))


def test_a_refresh_that_fails_on_the_server_is_not_treated_as_revoked() -> None:
    serve({("POST", TOKEN_GOOGLE): (500, {})})
    with pytest.raises(IntegrationError) as excinfo:
        run(refresh("google_calendar", "live-refresh"))
    assert not isinstance(excinfo.value, AuthorizationRevokedError)
    assert excinfo.value.retryable is True


# ---------------------------------------------------------------- revocation


def test_google_revocation_succeeds_and_prefers_the_refresh_token() -> None:
    seen: list = []
    serve({("POST", REVOKE_GOOGLE): (200, {})}, seen)
    assert run(revoke("google_calendar", "rt-1", "at-1")) is True
    assert seen[0].content == b"token=rt-1"


def test_google_revocation_falls_back_to_the_access_token() -> None:
    seen: list = []
    serve({("POST", REVOKE_GOOGLE): (200, {})}, seen)
    assert run(revoke("google_calendar", None, "at-1")) is True
    assert seen[0].content == b"token=at-1"


def test_google_treats_a_token_it_already_considers_invalid_as_revoked() -> None:
    serve({("POST", REVOKE_GOOGLE): (400, {"error": "invalid_token"})})
    assert run(revoke("google_calendar", "rt-1", "at-1")) is True


def test_google_revocation_that_fails_on_the_server_is_raised() -> None:
    serve({("POST", REVOKE_GOOGLE): (500, {})})
    with pytest.raises(IntegrationError):
        run(revoke("google_calendar", "rt-1", "at-1"))


def test_microsoft_has_no_revocation_endpoint() -> None:
    serve({})
    assert run(revoke("outlook_calendar", "rt-1", "at-1")) is False


def test_salesforce_revocation_posts_the_refresh_token() -> None:
    seen: list = []
    serve({("POST", SF_REVOKE): (200, None)}, seen)
    assert run(revoke("salesforce", "5Aep", "00D")) is True
    assert seen[0].content == b"token=5Aep"


def test_hubspot_revocation_deletes_the_refresh_token() -> None:
    serve({("DELETE", HUBSPOT_REFRESH): (204, None)})
    assert run(revoke("hubspot", "rt-1", "at-1")) is True


def test_hubspot_refresh_token_already_gone_counts_as_revoked() -> None:
    serve({("DELETE", HUBSPOT_REFRESH): (404, {})})
    assert run(revoke("hubspot", "rt-1", "at-1")) is True


def test_hubspot_without_a_refresh_token_has_nothing_to_revoke() -> None:
    serve({})
    assert run(revoke("hubspot", None, "at-1")) is False


# ---------------------------------------------------------------- account labels


def test_google_account_label_is_the_signed_in_email() -> None:
    serve(
        {
            ("GET", "https://openidconnect.googleapis.com/v1/userinfo"): (
                200,
                {"email": " owner@example.test "},
            )
        }
    )
    assert run(account_label("google_calendar", "at", None)) == "owner@example.test"


def test_an_account_label_that_is_blank_is_refused() -> None:
    serve(
        {
            ("GET", "https://openidconnect.googleapis.com/v1/userinfo"): (
                200,
                {"email": "   "},
            )
        }
    )
    with pytest.raises(IntegrationError, match="did not return an account name"):
        run(account_label("google_calendar", "at", None))


def test_outlook_label_prefers_the_mailbox_and_falls_back_to_the_principal_name() -> (
    None
):
    url = "https://graph.microsoft.com/v1.0/me"
    serve(
        {("GET", url): (200, {"mail": None, "userPrincipalName": "upn@example.test"})}
    )
    assert run(account_label("outlook_calendar", "at", None)) == "upn@example.test"


def test_outlook_label_without_any_name_is_refused() -> None:
    serve({("GET", "https://graph.microsoft.com/v1.0/me"): (200, {"mail": None})})
    with pytest.raises(IntegrationError):
        run(account_label("outlook_calendar", "at", None))


def test_salesforce_label_is_the_preferred_username_on_the_instance() -> None:
    serve(
        {
            ("GET", f"{SF_INSTANCE}/services/oauth2/userinfo"): (
                200,
                {"preferred_username": "crm@example.test"},
            )
        }
    )
    assert run(account_label("salesforce", "00D", SF_INSTANCE)) == "crm@example.test"


def test_salesforce_label_needs_the_instance_address() -> None:
    serve({})
    with pytest.raises(IntegrationError, match="did not return an instance URL"):
        run(account_label("salesforce", "00D", None))


def test_hubspot_label_names_the_portal() -> None:
    serve(
        {
            ("GET", "https://api.hubapi.com/account-info/v3/details"): (
                200,
                {"portalId": 4417},
            )
        }
    )
    assert run(account_label("hubspot", "CJ", None)) == "HubSpot portal 4417"


def test_hubspot_label_without_a_portal_is_refused() -> None:
    serve({("GET", "https://api.hubapi.com/account-info/v3/details"): (200, {})})
    with pytest.raises(IntegrationError):
        run(account_label("hubspot", "CJ", None))


# ---------------------------------------------------------------- calendar bookings


def _booking(**overrides) -> BookingEvent:
    values = {
        "appointment_id": "00000000-0000-0000-0000-000000000001",
        "title": "Consultation",
        "description": None,
        "start_local": datetime(2027, 1, 12, 14, 0),
        "end_local": None,
        "timezone_name": "UTC",
    }
    values.update(overrides)
    return BookingEvent(**values)


def test_wall_clock_times_convert_through_the_appointment_zone() -> None:
    assert to_utc(datetime(2027, 7, 1, 10, 0), "Europe/London") == datetime(
        2027, 7, 1, 9, 0
    )
    assert to_utc(datetime(2027, 1, 12, 10, 0), "Europe/London") == datetime(
        2027, 1, 12, 10, 0
    )


def test_an_unknown_zone_name_falls_back_to_utc() -> None:
    assert to_utc(datetime(2027, 1, 12, 10, 0), "Mars/Olympus") == datetime(
        2027, 1, 12, 10, 0
    )


def test_a_booking_without_an_end_lasts_one_hour_and_a_reversed_end_is_corrected() -> (
    None
):
    seen: list = []
    serve({("POST", calendar_api.GOOGLE_EVENTS_URL): (200, {"id": "e1"})}, seen)
    run(calendar_api.create_event("google_calendar", "at", _booking()))
    body = json.loads(seen[0].content)
    assert body["start"]["dateTime"] == "2027-01-12T14:00:00Z"
    assert body["end"]["dateTime"] == "2027-01-12T15:00:00Z"

    seen.clear()
    serve({("POST", calendar_api.GOOGLE_EVENTS_URL): (200, {"id": "e2"})}, seen)
    run(
        calendar_api.create_event(
            "google_calendar",
            "at",
            _booking(end_local=datetime(2027, 1, 12, 13, 0), description="Bring ID"),
        )
    )
    body = json.loads(seen[0].content)
    assert body["end"]["dateTime"] == "2027-01-12T15:00:00Z"
    assert body["description"] == "Bring ID"


def test_a_graph_booking_is_sent_in_utc_with_a_timezone_name() -> None:
    seen: list = []
    serve({("POST", calendar_api.GRAPH_EVENTS_URL): (201, {"id": "AAMk"})}, seen)
    assert (
        run(calendar_api.create_event("outlook_calendar", "at", _booking())) == "AAMk"
    )
    body = json.loads(seen[0].content)
    assert body["start"] == {"dateTime": "2027-01-12T14:00:00", "timeZone": "UTC"}
    assert body["body"] == {"contentType": "text", "content": ""}


def test_a_booking_the_provider_does_not_identify_is_refused() -> None:
    serve({("POST", calendar_api.GOOGLE_EVENTS_URL): (200, {})})
    with pytest.raises(IntegrationError, match="did not return an event ID"):
        run(calendar_api.create_event("google_calendar", "at", _booking()))


def test_an_event_is_updated_at_the_provider_it_was_booked_on() -> None:
    seen: list = []
    serve({("PATCH", f"{calendar_api.GRAPH_EVENTS_URL}/AAMk%2Fx"): (200, {})}, seen)
    run(calendar_api.update_event("outlook_calendar", "at", "AAMk/x", _booking()))
    assert seen[0].method == "PATCH"


def test_a_google_event_update_targets_the_primary_calendar() -> None:
    serve({("PATCH", f"{calendar_api.GOOGLE_EVENTS_URL}/evt_1"): (200, {})})
    run(calendar_api.update_event("google_calendar", "at", "evt_1", _booking()))


def test_an_update_for_a_deleted_event_reports_it_as_not_found() -> None:
    serve({("PATCH", f"{calendar_api.GOOGLE_EVENTS_URL}/evt_gone"): (404, {})})
    with pytest.raises(RemoteNotFoundError):
        run(calendar_api.update_event("google_calendar", "at", "evt_gone", _booking()))


@pytest.mark.parametrize("status", [404, 410])
def test_deleting_an_event_that_is_already_gone_counts_as_removed(status: int) -> None:
    serve({("DELETE", f"{calendar_api.GOOGLE_EVENTS_URL}/evt_1"): (status, {})})
    assert run(calendar_api.delete_event("google_calendar", "at", "evt_1")) is None


def test_deleting_an_event_that_fails_on_the_server_is_raised() -> None:
    serve({("DELETE", f"{calendar_api.GRAPH_EVENTS_URL}/AAMk"): (500, {})})
    with pytest.raises(IntegrationError) as excinfo:
        run(calendar_api.delete_event("outlook_calendar", "at", "AAMk"))
    assert excinfo.value.status_code == 500


# ---------------------------------------------------------------- notifications

SLACK = "https://hooks.slack.com/services/T000/B000/token"
TEAMS = "https://contoso.webhook.office.com/webhookb2/abc"
LOGIC = "https://prod-00.westus.logic.azure.com/workflows/x/invoke"


@pytest.mark.parametrize("url", [SLACK])
def test_a_slack_url_on_the_slack_host_is_accepted(url: str) -> None:
    serve({})
    assert notifications.validate_notification_url("slack", url) == url


@pytest.mark.parametrize(
    "url,message",
    [
        ("https://hooks.slack.com/other/T000", "Slack webhook URLs start with"),
        ("https://example.test/services/T000", "Slack webhook URLs start with"),
        ("http://hooks.slack.com/services/T000", "https://"),
    ],
)
def test_a_url_that_is_not_a_slack_webhook_is_refused(url: str, message: str) -> None:
    serve({})
    with pytest.raises(notifications.NotificationUrlError, match=message):
        notifications.validate_notification_url("slack", url)


@pytest.mark.parametrize("url", [TEAMS, LOGIC])
def test_teams_workflow_and_connector_urls_are_accepted(url: str) -> None:
    serve({})
    assert notifications.validate_notification_url("teams", url) == url


def test_a_url_that_is_not_a_teams_webhook_is_refused() -> None:
    serve({})
    with pytest.raises(notifications.NotificationUrlError, match="Teams webhook URLs"):
        notifications.validate_notification_url("teams", "https://example.test/hook")


def test_a_notification_url_that_fails_the_endpoint_checks_is_reported_as_such() -> (
    None
):
    serve({})
    with pytest.raises(notifications.NotificationUrlError):
        notifications.validate_notification_url("slack", "https://localhost/services/x")


def _envelope(event_type: str, data: dict | None = None) -> dict:
    return {"type": event_type, "data": data or {}}


def test_each_event_has_a_short_readable_summary() -> None:
    assert notifications.summarize(
        _envelope(
            EVENT_APPOINTMENT_REQUESTED, {"title": "Visit", "contact_name": "Ada"}
        )
    ) == ("New appointment request: Visit from Ada")
    assert notifications.summarize(
        _envelope(EVENT_APPOINTMENT_CREATED, {"title": "Visit", "contact_name": "Ada"})
    ) == ("Appointment booked: Visit for Ada at no time set")
    assert (
        notifications.summarize(
            _envelope(
                EVENT_APPOINTMENT_CREATED,
                {
                    "title": "Visit",
                    "contact_name": "Ada",
                    "start_time": "2027-01-12T09:00:00",
                },
            )
        )
        == "Appointment booked: Visit for Ada at 2027-01-12T09:00:00"
    )
    assert notifications.summarize(
        _envelope(
            EVENT_APPOINTMENT_UPDATED,
            {"title": "Visit", "contact_name": "Ada", "status": "cancelled"},
        )
    ) == ("Appointment updated: Visit for Ada (cancelled)")
    assert (
        notifications.summarize(
            _envelope(EVENT_CONTACT_CREATED, {"name": "Grace Hopper"})
        )
        == "New contact: Grace Hopper"
    )
    assert (
        notifications.summarize(_envelope(TEST_EVENT))
        == "VoiceDesk AI test message: this channel is connected."
    )
    assert (
        notifications.summarize(_envelope("something.else"))
        == "VoiceDesk AI event: something.else"
    )


def test_a_summary_is_cut_to_the_maximum_length() -> None:
    long_title = "x" * 1000
    text = notifications.summarize(
        _envelope(
            EVENT_APPOINTMENT_REQUESTED, {"title": long_title, "contact_name": "Ada"}
        )
    )
    assert len(text) == notifications.MAX_SUMMARY_CHARACTERS


def test_slack_and_teams_receive_their_own_payload_shapes() -> None:
    envelope = _envelope(TEST_EVENT)
    assert notifications.payload_for("slack", envelope) == {
        "text": "VoiceDesk AI test message: this channel is connected."
    }
    teams = notifications.payload_for("teams", envelope)
    assert teams["type"] == "message"
    assert teams["attachments"][0]["content"]["type"] == "AdaptiveCard"


def test_a_posted_notification_returns_the_channel_status() -> None:
    seen: list = []
    serve({("POST", SLACK): (200, None)}, seen)
    status = run(notifications.post_notification("slack", SLACK, _envelope(TEST_EVENT)))
    assert status == 200
    assert json.loads(seen[0].content)["text"].startswith("VoiceDesk AI test message")


def test_a_notification_the_channel_refuses_is_raised() -> None:
    serve({("POST", TEAMS): (500, None)})
    with pytest.raises(IntegrationError):
        run(notifications.post_notification("teams", TEAMS, _envelope(TEST_EVENT)))


# ---------------------------------------------------------------- outbound webhook URLs and signatures


def test_an_endpoint_url_must_be_a_plain_https_url_to_a_public_host() -> None:
    serve({})
    assert (
        validate_endpoint_url("https://Hooks.Partner.Example.test/in")[1]
        == "hooks.partner.example.test"
    )
    assert validate_endpoint_url("https://8.8.8.8/in") == (
        "https://8.8.8.8/in",
        "8.8.8.8",
    )


@pytest.mark.parametrize(
    "url,message",
    [
        ("   ", "up to 2048 characters"),
        ("https://" + "a" * 2050 + ".test/", "up to 2048 characters"),
        ("http://hooks.partner.example.test/in", "must start with https://"),
        (
            "https://user:secret@hooks.partner.example.test/in",
            "must not contain a username",
        ),
        ("https://hooks.partner.example.test:99999x/in", "invalid port"),
        ("https:///in", "must include a host name"),
        ("https://localhost/in", "public host"),
        ("https://api.internal/in", "public host"),
        ("https://10.0.0.1/in", "public address"),
    ],
)
def test_an_unsafe_endpoint_url_is_refused_with_a_reason(
    url: str, message: str
) -> None:
    serve({})
    with pytest.raises(EndpointUrlError, match=message):
        validate_endpoint_url(url)


def test_a_host_that_does_not_resolve_is_refused() -> None:
    override_transport(None, resolver=lambda host: [])
    with pytest.raises(EndpointUrlError, match="could not be resolved"):
        validate_endpoint_url("https://nowhere.partner.example.test/in")


def test_a_host_that_resolves_to_an_internal_address_is_refused() -> None:
    override_transport(None, resolver=lambda host: ["10.1.2.3"])
    with pytest.raises(EndpointUrlError, match="public address"):
        validate_endpoint_url("https://rebind.partner.example.test/in")


def test_a_signature_is_checked_against_the_exact_body_and_a_fresh_timestamp() -> None:
    secret = webhooks.new_signing_secret()
    body = b'{"type":"contact.created"}'
    now = int(time.time())
    header = webhooks.sign(secret, body, now)
    assert header.startswith(f"t={now},v1=")
    assert webhooks.verify_signature(secret, header, body, now=now) is True
    assert (
        webhooks.verify_signature(secret, header, b'{"type":"tampered"}', now=now)
        is False
    )
    assert (
        webhooks.verify_signature(
            secret, header, body, now=now + webhooks.SIGNATURE_TOLERANCE_SECONDS + 1
        )
        is False
    )
    assert (
        webhooks.verify_signature(webhooks.new_signing_secret(), header, body, now=now)
        is False
    )


@pytest.mark.parametrize(
    "header",
    ["", "v1=abcd", "t=notanumber,v1=abcd", "t=1700000000"],
)
def test_a_malformed_signature_header_never_verifies(header: str) -> None:
    assert webhooks.verify_signature("whsec_x", header, b"{}", now=1700000000) is False


def test_signing_secrets_have_the_documented_prefix_and_length() -> None:
    secret = webhooks.new_signing_secret()
    assert secret.startswith(webhooks.SECRET_PREFIX)
    assert len(secret) > len(webhooks.SECRET_PREFIX) + 40
    assert secret != webhooks.new_signing_secret()


def test_the_documented_header_names_are_stable() -> None:
    assert webhooks.SIGNATURE_HEADER == "X-VoiceDesk-Signature"
    assert webhooks.EVENT_HEADER == "X-VoiceDesk-Event"
    assert webhooks.DELIVERY_HEADER == "X-VoiceDesk-Delivery"
