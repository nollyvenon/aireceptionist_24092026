import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.config import PLACEHOLDER_SECRET_KEYS, Settings

VALID_SECRET_KEY = "x" * 40
VALID_DATABASE_URL = "postgresql://voicedesk:not-a-placeholder@localhost:5432/voicedesk_test"
VALID_PROVIDER_KEY = Fernet.generate_key().decode()


def _build(**overrides) -> Settings:
    """Build a Settings instance in-process, ignoring any .env file on disk."""
    values = {
        "DATABASE_URL": VALID_DATABASE_URL,
        "SECRET_KEY": VALID_SECRET_KEY,
        "PROVIDER_ENCRYPTION_KEY": VALID_PROVIDER_KEY,
        **overrides,
    }
    return Settings(_env_file=None, **values)


def test_placeholder_database_password_is_rejected() -> None:
    with pytest.raises(ValidationError, match="placeholder password"):
        _build(DATABASE_URL="postgresql://voicedesk:dev_password_change_in_prod@localhost/db")


def test_wildcard_cors_origin_is_rejected() -> None:
    with pytest.raises(ValidationError, match="wildcard"):
        _build(CORS_ORIGINS=["*"])


def test_placeholder_secret_key_is_rejected() -> None:
    (placeholder,) = PLACEHOLDER_SECRET_KEYS
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        _build(SECRET_KEY=placeholder)


def test_empty_allowed_hosts_fall_back_to_the_development_defaults() -> None:
    settings = _build(ENVIRONMENT="development", ALLOWED_HOSTS=[])

    assert settings.ALLOWED_HOSTS == ["localhost", "127.0.0.1"]


def test_empty_allowed_hosts_fall_back_to_the_production_defaults() -> None:
    settings = _build(ENVIRONMENT="production", ALLOWED_HOSTS=[])

    assert settings.ALLOWED_HOSTS == ["voicedesk.ai", "*.voicedesk.ai"]


def test_explicit_allowed_hosts_are_kept_as_given() -> None:
    settings = _build(ENVIRONMENT="production", ALLOWED_HOSTS=["app.example.com"])

    assert settings.ALLOWED_HOSTS == ["app.example.com"]


def test_debug_is_enabled_only_in_development() -> None:
    assert _build(ENVIRONMENT="development").DEBUG is True
    assert _build(ENVIRONMENT="staging").DEBUG is False
    assert _build(ENVIRONMENT="production").DEBUG is False


def test_provider_encryption_key_must_be_a_fernet_key() -> None:
    with pytest.raises(ValidationError, match="PROVIDER_ENCRYPTION_KEY"):
        _build(PROVIDER_ENCRYPTION_KEY="change-me")
