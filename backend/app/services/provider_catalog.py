"""The providers a workspace can connect, the fields each one needs, and their formats.

Only the fields listed here are accepted and stored. Each value is checked against a
pattern before it is saved, so a pasted value from the wrong field is caught on save.
"""

import re
from dataclasses import dataclass


class UnknownProviderError(LookupError):
    """No provider with this key exists in the catalog."""


class CredentialValidationError(ValueError):
    """One or more credential values are missing, malformed or not part of the provider."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("; ".join(problems))


@dataclass(frozen=True)
class CredentialField:
    name: str
    label: str
    secret: bool
    pattern: str
    hint: str


@dataclass(frozen=True)
class ProviderDefinition:
    key: str
    label: str
    description: str
    fields: tuple[CredentialField, ...]


PROVIDERS: dict[str, ProviderDefinition] = {
    "twilio": ProviderDefinition(
        key="twilio",
        label="Twilio",
        description="Phone numbers, inbound and outbound calls, and SMS.",
        fields=(
            CredentialField(
                "account_sid", "Account SID", False, r"AC[0-9a-fA-F]{32}",
                "starts with AC and has 34 characters.",
            ),
            CredentialField(
                "auth_token", "Auth token", True, r"[0-9a-fA-F]{32}",
                "is 32 hexadecimal characters.",
            ),
        ),
    ),
    "openai": ProviderDefinition(
        key="openai",
        label="OpenAI",
        description="Language model, speech-to-text and embeddings.",
        fields=(
            CredentialField(
                "api_key", "API key", True, r"sk-[A-Za-z0-9_\-]{20,}",
                "starts with sk- and is at least 23 characters.",
            ),
        ),
    ),
    "elevenlabs": ProviderDefinition(
        key="elevenlabs",
        label="ElevenLabs",
        description="Text-to-speech voices for the receptionist.",
        fields=(
            CredentialField(
                "api_key", "API key", True, r"[A-Za-z0-9_\-]{20,}",
                "is at least 20 letters or digits.",
            ),
        ),
    ),
    "stripe": ProviderDefinition(
        key="stripe",
        label="Stripe",
        description="Subscriptions and invoice payments, in test or live mode.",
        fields=(
            CredentialField(
                "secret_key", "Secret key", True, r"sk_(test|live)_[A-Za-z0-9]{16,}",
                "starts with sk_test_ or sk_live_. Restricted keys are not supported.",
            ),
            CredentialField(
                "publishable_key", "Publishable key", False, r"pk_(test|live)_[A-Za-z0-9]{16,}",
                "starts with pk_test_ or pk_live_.",
            ),
            CredentialField(
                "webhook_secret", "Webhook signing secret", True, r"whsec_[A-Za-z0-9_]{16,}",
                "starts with whsec_. Copy it from the webhook endpoint that points at this workspace's billing webhook.",
            ),
        ),
    ),
}


def get_provider(key: str) -> ProviderDefinition:
    try:
        return PROVIDERS[key]
    except KeyError as exc:
        raise UnknownProviderError(key) from exc


def validate_credentials(definition: ProviderDefinition, credentials: dict[str, str]) -> dict[str, str]:
    """Return the trimmed values for the provider's fields, or raise with every problem found."""
    known = {field.name for field in definition.fields}
    problems: list[str] = []

    unknown = sorted(set(credentials) - known)
    if unknown:
        problems.append(f"Unknown field(s): {', '.join(unknown)}.")

    cleaned: dict[str, str] = {}
    for field in definition.fields:
        value = credentials.get(field.name, "").strip()
        if not value:
            problems.append(f"{field.label} is required.")
        elif not re.fullmatch(field.pattern, value):
            problems.append(f"{field.label}: {field.hint}")
        else:
            cleaned[field.name] = value

    if problems:
        raise CredentialValidationError(problems)
    return cleaned


def detect_mode(provider: str, credentials: dict[str, str]) -> str | None:
    """Stripe keys carry their mode in the prefix. Other providers have no mode."""
    if provider != "stripe":
        return None
    secret = credentials.get("secret_key", "")
    if secret.startswith("sk_live_"):
        return "live"
    if secret.startswith("sk_test_"):
        return "test"
    return None
