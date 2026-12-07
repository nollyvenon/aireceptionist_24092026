"""Every migration applies on an empty database, reverses one step, and re-applies cleanly."""

from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.database import Base
from tests.support import TEST_DATABASE_URL

BACKEND_DIR = Path(__file__).resolve().parents[1]
SCRATCH_DB = "vd_migration_roundtrip"


def _alembic_config() -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    return config


@pytest.fixture()
def scratch_url(monkeypatch: pytest.MonkeyPatch) -> str:
    base = make_url(TEST_DATABASE_URL)
    maintenance = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with maintenance.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{SCRATCH_DB}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{SCRATCH_DB}"'))
    url = base.set(database=SCRATCH_DB).render_as_string(hide_password=False)
    monkeypatch.setenv("DATABASE_URL", url)
    try:
        yield url
    finally:
        with maintenance.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{SCRATCH_DB}" WITH (FORCE)'))
        maintenance.dispose()


def _differences(url: str) -> list:
    engine = create_engine(url, future=True)
    try:
        with engine.connect() as connection:
            return compare_metadata(MigrationContext.configure(connection), Base.metadata)
    finally:
        engine.dispose()


def test_head_downgrade_one_step_and_upgrade_again_match_the_models(scratch_url: str) -> None:
    config = _alembic_config()

    command.upgrade(config, "head")
    assert _differences(scratch_url) == []

    command.downgrade(config, "-1")
    command.upgrade(config, "head")
    assert _differences(scratch_url) == []


def test_the_head_chains_onto_the_session_version_revision(scratch_url: str) -> None:
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_alembic_config())
    head = script.get_revision(script.get_current_head())

    assert script.get_current_head() == "010"
    assert head is not None
    assert head.revision == "010"
    assert head.down_revision == "009"
