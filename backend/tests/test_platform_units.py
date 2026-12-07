"""Unit tests for the platform console helpers: text matching, time normalisation, audit and log writers, and config rules."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.models.models import RoleEnum
from app.schemas.platform import BackupReport, PlanUpdate, SuspendRequest
from app.security.security import record_suspended_refusal
from app.services.platform_admins import PlatformAdminError, revoke_platform_admin
from app.services.platform_audit import changed_fields, record_platform_action
from app.services.platform_query import contains_pattern, escape_like, to_naive_utc
from app.services.system_logs import MAX_MESSAGE_LENGTH, add_system_log
from tests.support import run_db


class RecordingSession:
    """Collects the rows a writer stages, without a database."""

    def __init__(self) -> None:
        self.added: list = []

    def add(self, row) -> None:
        self.added.append(row)


# ---------- Text and time helpers ----------

def test_escape_like_neutralises_every_wildcard_and_the_escape_character() -> None:
    assert escape_like("50%_off\\") == "50\\%\\_off\\\\"


def test_contains_pattern_matches_the_text_anywhere_and_literally() -> None:
    assert contains_pattern("a_b") == "%a\\_b%"


def test_to_naive_utc_converts_offset_times_and_passes_naive_times_through() -> None:
    assert to_naive_utc(None) is None
    naive = datetime(2026, 5, 1, 9, 30)
    assert to_naive_utc(naive) == naive
    offset = datetime(2026, 5, 1, 11, 30, tzinfo=timezone(timedelta(hours=2)))
    assert to_naive_utc(offset) == datetime(2026, 5, 1, 9, 30)
    assert to_naive_utc(offset).tzinfo is None


def test_changed_fields_lists_only_the_keys_that_moved() -> None:
    changes = changed_fields({"a": 1, "b": "x"}, {"a": 2, "b": "x", "c": None})

    assert changes == {"a": {"from": 1, "to": 2}, "c": {"from": None, "to": None}}


def test_a_key_that_disappears_is_reported_as_moved_to_none() -> None:
    assert changed_fields({"a": 1, "b": 2}, {"a": 1}) == {"b": {"from": 2, "to": None}}


# ---------- Writers ----------

def test_a_system_log_row_truncates_long_messages_and_defaults_details() -> None:
    session = RecordingSession()

    add_system_log(session, level="info", component="backup", message="x" * (MAX_MESSAGE_LENGTH + 50))

    row = session.added[0]
    assert len(row.message) == MAX_MESSAGE_LENGTH
    assert row.details == {}


def test_a_system_log_rejects_an_unknown_level() -> None:
    with pytest.raises(ValueError, match="Unknown system log level"):
        add_system_log(RecordingSession(), level="debug", component="backup", message="nope")


def test_a_platform_audit_row_from_the_cli_has_no_request_metadata() -> None:
    session = RecordingSession()

    record_platform_action(
        session,
        request=None,
        actor_user_id=None,
        action="platform_admin.granted",
        target_type="user",
        target_id="u-1",
        changes={},
    )

    row = session.added[0]
    assert row.ip_address is None
    assert row.user_agent is None
    assert row.tenant_id is None


def test_a_platform_audit_row_from_a_request_records_address_and_agent() -> None:
    session = RecordingSession()
    request = SimpleNamespace(
        client=SimpleNamespace(host="203.0.113.9"),
        headers={"user-agent": "ops-console/1.0"},
    )

    record_platform_action(
        session,
        request=request,
        actor_user_id=uuid4(),
        action="tenant.suspended",
        target_type="tenant",
        target_id="t-1",
        changes={"reason": "Fraud review"},
    )

    row = session.added[0]
    assert row.ip_address == "203.0.113.9"
    assert row.user_agent == "ops-console/1.0"


def test_a_request_without_a_client_address_records_no_address() -> None:
    session = RecordingSession()
    request = SimpleNamespace(client=None, headers={})

    record_platform_action(
        session,
        request=request,
        actor_user_id=None,
        action="plan.created",
        target_type="plan",
        target_id="growth",
        changes={},
    )

    assert session.added[0].ip_address is None


def test_a_session_user_id_that_is_not_a_uuid_is_ignored_without_touching_the_database() -> None:
    result = asyncio.run(record_suspended_refusal(None, "not-a-uuid", "api"))  # type: ignore[arg-type]

    assert result is None


def test_a_refusal_for_an_unknown_user_writes_no_log() -> None:
    async def work(db):
        await record_suspended_refusal(db, str(uuid4()), "api")
        from sqlalchemy import select
        from app.models.models import SystemLog

        return (await db.execute(select(SystemLog))).scalars().all()

    assert run_db(work) == []


def test_revoking_with_a_role_outside_the_tenant_set_is_refused() -> None:
    async def work(db):
        with pytest.raises(PlatformAdminError, match="not a role a tenant member can hold"):
            await revoke_platform_admin(db, email="nobody@example.com", role=RoleEnum.SUPER_ADMIN)

    run_db(work)


# ---------- Request models ----------

def test_a_suspension_reason_is_trimmed_and_must_have_content() -> None:
    assert SuspendRequest(reason="  Chargeback review  ").reason == "Chargeback review"
    with pytest.raises(ValidationError):
        SuspendRequest(reason="   ")


def test_a_plan_update_only_carries_the_fields_that_were_sent() -> None:
    update = PlanUpdate(monthly_price_cents=None)

    assert update.model_dump(exclude_unset=True) == {"monthly_price_cents": None}


def test_a_backup_report_is_stored_in_utc_and_its_times_must_be_ordered() -> None:
    report = BackupReport(
        kind="database",
        status="succeeded",
        started_at="2026-03-01T12:00:00+02:00",
        finished_at="2026-03-01T12:05:00+02:00",
    )

    assert report.started_at == datetime(2026, 3, 1, 10, 0, 0)
    with pytest.raises(ValidationError, match="finished_at cannot be earlier"):
        BackupReport(
            kind="files",
            status="failed",
            started_at="2026-03-01T12:00:00Z",
            finished_at="2026-03-01T11:00:00Z",
        )


# ---------- Configuration rules ----------

def _settings(**overrides) -> dict:
    from cryptography.fernet import Fernet

    return {
        "DATABASE_URL": "postgresql://user:secret@localhost:5432/voicedesk",
        "SECRET_KEY": "x" * 40,
        "PROVIDER_ENCRYPTION_KEY": Fernet.generate_key().decode(),
        "ENVIRONMENT": "test",
        **overrides,
    }


def test_a_backup_report_token_must_be_long_enough_when_it_is_set() -> None:
    with pytest.raises(ValidationError, match="BACKUP_REPORT_TOKEN must be at least"):
        Settings(**_settings(BACKUP_REPORT_TOKEN="too-short"))


def test_a_long_backup_report_token_is_accepted_and_empty_disables_the_endpoint() -> None:
    assert Settings(**_settings(BACKUP_REPORT_TOKEN="t" * 40)).BACKUP_REPORT_TOKEN == "t" * 40
    assert Settings(**_settings()).BACKUP_REPORT_TOKEN == ""


def test_the_backup_age_limit_must_be_at_least_one_hour() -> None:
    with pytest.raises(ValidationError, match="BACKUP_MAX_AGE_HOURS must be at least 1"):
        Settings(**_settings(BACKUP_MAX_AGE_HOURS=0))


def test_platform_admins_must_use_two_factor_by_default() -> None:
    assert Settings(**_settings()).PLATFORM_ADMIN_REQUIRE_MFA is True
