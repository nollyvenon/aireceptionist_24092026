"""The provider catalog defines which fields each provider needs and checks their format."""

import pytest

from app.services.provider_catalog import (
    PROVIDERS,
    CredentialValidationError,
    UnknownProviderError,
    detect_mode,
    get_provider,
    validate_credentials,
)

SID = "AC" + "a" * 32
TOKEN = "b" * 32
OPENAI_KEY = "sk-" + "c" * 24
STRIPE_TEST = {"secret_key": "sk_test_" + "e" * 24, "publishable_key": "pk_test_" + "f" * 24}


def test_the_catalog_covers_the_four_live_providers_in_display_order() -> None:
    assert list(PROVIDERS) == ["twilio", "openai", "elevenlabs", "stripe"]


def test_valid_values_are_trimmed_and_returned() -> None:
    cleaned = validate_credentials(get_provider("openai"), {"api_key": f"  {OPENAI_KEY}  "})

    assert cleaned == {"api_key": OPENAI_KEY}


def test_every_problem_is_reported_together() -> None:
    with pytest.raises(CredentialValidationError) as excinfo:
        validate_credentials(get_provider("twilio"), {"account_sid": "not-a-sid"})

    problems = excinfo.value.problems
    assert len(problems) == 2
    assert any(problem.startswith("Account SID") for problem in problems)
    assert "Auth token is required." in problems


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(CredentialValidationError, match="Unknown field"):
        validate_credentials(get_provider("openai"), {"api_key": OPENAI_KEY, "org_id": "x"})


def test_stripe_restricted_keys_are_not_accepted_as_secret_keys() -> None:
    restricted = {"secret_key": "rk_test_" + "e" * 24, "publishable_key": STRIPE_TEST["publishable_key"]}

    with pytest.raises(CredentialValidationError, match="Secret key"):
        validate_credentials(get_provider("stripe"), restricted)


def test_unknown_providers_are_rejected() -> None:
    with pytest.raises(UnknownProviderError):
        get_provider("sendgrid")


@pytest.mark.parametrize(
    ("provider", "credentials", "expected"),
    [
        ("stripe", {"secret_key": "sk_live_" + "e" * 24}, "live"),
        ("stripe", {"secret_key": "sk_test_" + "e" * 24}, "test"),
        ("twilio", {"account_sid": SID, "auth_token": TOKEN}, None),
        ("openai", {"api_key": OPENAI_KEY}, None),
    ],
)
def test_stripe_mode_comes_from_the_secret_key_prefix(provider, credentials, expected) -> None:
    assert detect_mode(provider, credentials) == expected
