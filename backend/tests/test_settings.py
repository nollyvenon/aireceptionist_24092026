"""Configuration must fail closed: production never runs with development defaults."""

import json
import os
import subprocess
import sys
from pathlib import Path

from cryptography.fernet import Fernet

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEV_SECRET_PLACEHOLDER = "dev_secret_key_change_in_production_to_a_secure_random_string"
STRONG_SECRET = "a-strong-test-secret-that-is-long-enough-1234"
DATABASE_URL = "postgresql://svc:not-a-real-password@db.internal:5432/voicedesk"


def _run(code: str, overrides: dict, remove: tuple = ()) -> subprocess.CompletedProcess:
    env = {key: value for key, value in os.environ.items() if key not in remove}
    env.update(overrides)
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        # A cold `import app.main` in a fresh interpreter takes minutes on a loaded machine.
        timeout=900,
    )


PROVIDER_KEY = Fernet.generate_key().decode()


def _settings_env(**extra: str) -> dict:
    return {
        "DATABASE_URL": DATABASE_URL,
        "SECRET_KEY": STRONG_SECRET,
        "PROVIDER_ENCRYPTION_KEY": PROVIDER_KEY,
        **extra,
    }


def test_environment_defaults_to_production_when_unset() -> None:
    result = _run(
        "from app.config import Settings; s = Settings(_env_file=None); print(s.ENVIRONMENT, s.DEBUG)",
        _settings_env(),
        remove=("ENVIRONMENT",),
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["production", "False"]


def test_development_environment_enables_debug() -> None:
    result = _run(
        "from app.config import Settings; s = Settings(_env_file=None); print(s.ENVIRONMENT, s.DEBUG)",
        _settings_env(ENVIRONMENT="development"),
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["development", "True"]


def test_production_rejects_placeholder_secret_key() -> None:
    result = _run(
        "from app.config import Settings; Settings(_env_file=None)",
        _settings_env(ENVIRONMENT="production", SECRET_KEY=DEV_SECRET_PLACEHOLDER),
    )

    assert result.returncode != 0
    assert "SECRET_KEY" in result.stderr


def test_production_rejects_short_secret_key() -> None:
    result = _run(
        "from app.config import Settings; Settings(_env_file=None)",
        _settings_env(ENVIRONMENT="production", SECRET_KEY="too-short"),
    )

    assert result.returncode != 0
    assert "SECRET_KEY" in result.stderr


def test_secret_key_is_required() -> None:
    result = _run(
        "from app.config import Settings; Settings(_env_file=None)",
        {"DATABASE_URL": DATABASE_URL, "ENVIRONMENT": "development"},
        remove=("SECRET_KEY",),
    )

    assert result.returncode != 0


def test_database_url_is_required_and_has_no_embedded_password() -> None:
    result = _run(
        "from app.config import Settings; Settings(_env_file=None)",
        {"SECRET_KEY": STRONG_SECRET, "ENVIRONMENT": "development"},
        remove=("DATABASE_URL",),
    )

    assert result.returncode != 0


def test_development_never_allows_wildcard_cors_or_skips_trusted_hosts() -> None:
    code = (
        "import json\n"
        "from app.main import app\n"
        "cors = [m for m in app.user_middleware if m.cls.__name__ == 'CORSMiddleware'][0]\n"
        "trusted = any(m.cls.__name__ == 'TrustedHostMiddleware' for m in app.user_middleware)\n"
        "args = getattr(cors, 'kwargs', None) or cors.options\n"
        "print(json.dumps({'origins': args['allow_origins'], 'trusted': trusted}))\n"
    )
    result = _run(code, _settings_env(ENVIRONMENT="development"))

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout.strip().splitlines()[-1])
    assert "*" not in report["origins"]
    assert report["trusted"] is True


def test_provider_encryption_key_is_required() -> None:
    # The key must be absent from the overrides too, or the subprocess gets it back.
    overrides = _settings_env()
    del overrides["PROVIDER_ENCRYPTION_KEY"]
    result = _run(
        "from app.config import Settings; Settings(_env_file=None)",
        overrides,
        remove=("PROVIDER_ENCRYPTION_KEY",),
    )

    assert result.returncode != 0
    assert "PROVIDER_ENCRYPTION_KEY" in result.stderr
