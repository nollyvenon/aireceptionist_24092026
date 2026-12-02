"""Live connection checks call each provider's own endpoint and never echo a secret."""

import asyncio

import httpx
import pytest

from app.services.provider_checks import check_provider

SID = "AC" + "a" * 32
TOKEN = "b" * 32
OPENAI_KEY = "sk-" + "c" * 24
ELEVEN_KEY = "d" * 24
STRIPE_TEST_KEY = "sk_test_" + "e" * 24
STRIPE_LIVE_KEY = "sk_live_" + "e" * 24
STRIPE_PUBLISHABLE = "pk_test_" + "f" * 24

CREDENTIALS = {
    "twilio": {"account_sid": SID, "auth_token": TOKEN},
    "openai": {"api_key": OPENAI_KEY},
    "elevenlabs": {"api_key": ELEVEN_KEY},
    "stripe": {"secret_key": STRIPE_TEST_KEY, "publishable_key": STRIPE_PUBLISHABLE},
}


def _respond(status: int, seen: list) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json={})

    return httpx.MockTransport(handler)


def _unreachable() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    return httpx.MockTransport(handler)


def _check(provider: str, credentials: dict, transport: httpx.AsyncBaseTransport):
    return asyncio.run(check_provider(provider, credentials, transport=transport))


@pytest.mark.parametrize("provider", list(CREDENTIALS))
def test_a_successful_check_reports_the_provider_as_connected(provider: str) -> None:
    outcome = _check(provider, CREDENTIALS[provider], _respond(200, []))

    assert outcome.ok is True
    assert outcome.message.startswith("Connected to ")


def test_twilio_is_checked_with_basic_auth_on_the_account_resource() -> None:
    seen: list = []

    _check("twilio", CREDENTIALS["twilio"], _respond(200, seen))

    assert str(seen[0].url) == f"https://api.twilio.com/2010-04-01/Accounts/{SID}.json"
    assert seen[0].headers["authorization"].startswith("Basic ")


def test_openai_is_checked_with_a_bearer_key_on_the_model_list() -> None:
    seen: list = []

    _check("openai", CREDENTIALS["openai"], _respond(200, seen))

    assert str(seen[0].url) == "https://api.openai.com/v1/models"
    assert seen[0].headers["authorization"] == f"Bearer {OPENAI_KEY}"


def test_elevenlabs_is_checked_with_its_api_key_header() -> None:
    seen: list = []

    _check("elevenlabs", CREDENTIALS["elevenlabs"], _respond(200, seen))

    assert str(seen[0].url) == "https://api.elevenlabs.io/v1/user"
    assert seen[0].headers["xi-api-key"] == ELEVEN_KEY


def test_stripe_is_checked_on_balance_and_the_message_names_the_mode() -> None:
    seen: list = []

    test_outcome = _check(
        "stripe", {"secret_key": STRIPE_TEST_KEY, "publishable_key": STRIPE_PUBLISHABLE}, _respond(200, seen)
    )
    live_outcome = _check(
        "stripe", {"secret_key": STRIPE_LIVE_KEY, "publishable_key": "pk_live_" + "f" * 24}, _respond(200, seen)
    )

    assert str(seen[0].url) == "https://api.stripe.com/v1/balance"
    assert test_outcome.message == "Connected to Stripe in test mode."
    assert live_outcome.message == "Connected to Stripe in live mode."


@pytest.mark.parametrize("status", [401, 403])
def test_rejected_credentials_fail_without_echoing_the_secret(status: int) -> None:
    outcome = _check("openai", CREDENTIALS["openai"], _respond(status, []))

    assert outcome.ok is False
    assert "rejected these credentials" in outcome.message
    assert OPENAI_KEY not in outcome.message


def test_other_http_errors_report_the_status_code() -> None:
    outcome = _check("elevenlabs", CREDENTIALS["elevenlabs"], _respond(500, []))

    assert outcome.ok is False
    assert outcome.message == "ElevenLabs returned HTTP 500."


def test_an_unreachable_provider_is_reported_as_unreachable() -> None:
    outcome = _check("twilio", CREDENTIALS["twilio"], _unreachable())

    assert outcome.ok is False
    assert outcome.message == "Could not reach Twilio. Check the network and try again."
