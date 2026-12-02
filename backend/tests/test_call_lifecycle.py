"""Call lifecycle rules below the HTTP layer: status order, summaries, retention and the daily retention run."""

from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.config import settings
from app.models.models import BackgroundJob, Call, Tenant
from app.services import call_lifecycle as lifecycle
from app.services.clock import utc_now
from app.services.jobs import registered_kinds
from tests.support import FakeTwilio, Seed, rows, run_db, update_row

RECORDING_SID = "RE" + "1" * 32


def _job(tenant_id, call_id=None) -> SimpleNamespace:
    """The handlers read only tenant_id and payload, so a plain record stands in for a queued job."""
    payload = {"call_id": str(call_id)} if call_id is not None else {}
    return SimpleNamespace(tenant_id=tenant_id, payload=payload)


class _Summaries:
    def __init__(self, summary: str, sentiment: dict | None = None) -> None:
        self.summary = summary
        self.sentiment = sentiment or {"sentiment": "neutral"}

    def generate_call_summary(self, transcript: str) -> str:
        return self.summary

    def detect_sentiment(self, text: str) -> dict:
        return self.sentiment


def _use_ai(monkeypatch: pytest.MonkeyPatch, ai) -> None:
    async def connected(db, tenant_id):
        return ai

    monkeypatch.setattr(lifecycle, "optional_ai_service", connected)


@pytest.mark.parametrize(
    ("current", "incoming", "expected"),
    [
        ("incoming", "ringing", "ringing"),
        ("connected", "ringing", "connected"),
        ("completed", "connected", "completed"),
        ("connected", "transferred", "transferred"),
        ("connected", "mystery", "connected"),
    ],
)
def test_a_call_status_only_moves_forward(current: str, incoming: str, expected: str) -> None:
    assert lifecycle.advance_status(current, incoming) == expected


@pytest.mark.parametrize(
    ("provider", "status"),
    [
        ("queued", "incoming"),
        ("ringing", "ringing"),
        ("  IN-PROGRESS ", "connected"),
        ("completed", "completed"),
        ("busy", "missed"),
        ("no-answer", "missed"),
        ("canceled", "missed"),
        ("failed", "failed"),
    ],
)
def test_provider_statuses_map_onto_call_statuses(provider: str, status: str) -> None:
    assert lifecycle.map_provider_status(provider) == status


@pytest.mark.parametrize("provider", [None, "", "sparkling"])
def test_unknown_provider_statuses_map_to_nothing(provider: str | None) -> None:
    assert lifecycle.map_provider_status(provider) is None


def test_public_addresses_need_a_configured_base(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", "https://voice.example.test")
    assert lifecycle.public_url("/api/v1/x?y=1") == "https://voice.example.test/api/v1/x?y=1"

    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", None)
    with pytest.raises(lifecycle.PublicUrlNotConfiguredError, match="PUBLIC_BASE_URL"):
        lifecycle.public_url("/x")


def test_a_call_still_active_after_four_hours_stops_counting_against_capacity(seed: Seed) -> None:
    tenant = seed.tenant("acme-capacity")
    now = utc_now()
    seed.call(tenant, status="connected", started_at=now - timedelta(hours=5))
    seed.call(tenant, status="connected", started_at=now)

    count = run_db(lambda db: lifecycle.count_active_calls(db, tenant, now))

    assert count == 1


def test_a_summary_without_openai_is_rule_based_and_says_so(seed: Seed) -> None:
    tenant = seed.tenant("acme-summary-rule")
    call_id = seed.call(tenant, status="completed", call_metadata={"turns": 3})
    update_row(
        Call,
        call_id,
        transcript="Caller: hi\nAssistant: hello\n",
        duration_seconds=42,
        direction="inbound",
        call_outcome="lead_captured",
    )

    run_db(lambda db: lifecycle.summarize_call_job(db, _job(tenant, call_id)))

    (call,) = rows(Call, Call.id == call_id)
    assert call.summary == "Inbound call lasting 42 seconds with 3 caller turn(s). Outcome: lead_captured."
    assert call.call_metadata["summary_source"] == "rule_based"


def test_a_call_without_speech_says_so_in_its_summary(seed: Seed) -> None:
    tenant = seed.tenant("acme-summary-silent")
    call_id = seed.call(tenant, status="missed")

    run_db(lambda db: lifecycle.summarize_call_job(db, _job(tenant, call_id)))

    (call,) = rows(Call, Call.id == call_id)
    assert call.summary == "No speech was captured. Duration 0 seconds."


def test_an_ai_summary_is_used_when_openai_is_connected(seed: Seed, monkeypatch: pytest.MonkeyPatch) -> None:
    _use_ai(monkeypatch, _Summaries("Caller wants a visit on Friday.", {"sentiment": "positive"}))
    tenant = seed.tenant("acme-summary-ai")
    call_id = seed.call(tenant, status="completed")
    update_row(Call, call_id, transcript="I'd like a visit on Friday")

    run_db(lambda db: lifecycle.summarize_call_job(db, _job(tenant, call_id)))

    (call,) = rows(Call, Call.id == call_id)
    assert call.summary == "Caller wants a visit on Friday."
    assert call.sentiment == "positive"
    assert call.call_metadata["summary_source"] == "ai"


def test_an_empty_ai_summary_fails_the_job_so_it_is_retried(seed: Seed, monkeypatch: pytest.MonkeyPatch) -> None:
    _use_ai(monkeypatch, _Summaries(""))
    tenant = seed.tenant("acme-summary-empty")
    call_id = seed.call(tenant, status="completed")
    update_row(Call, call_id, transcript="hello")

    with pytest.raises(RuntimeError, match="unavailable"):
        run_db(lambda db: lifecycle.summarize_call_job(db, _job(tenant, call_id)))


def test_summaries_skip_missing_calls_and_other_workspaces_calls(seed: Seed) -> None:
    tenant = seed.tenant("acme-summary-scope")
    other = seed.tenant("acme-summary-other")
    foreign_call = seed.call(other, status="completed")
    update_row(Call, foreign_call, transcript="private words")

    run_db(lambda db: lifecycle.summarize_call_job(db, _job(tenant, uuid4())))
    run_db(lambda db: lifecycle.summarize_call_job(db, _job(tenant, foreign_call)))

    (call,) = rows(Call, Call.id == foreign_call)
    assert call.summary is None


def test_retention_removes_old_artifacts_at_the_provider_as_well(seed: Seed, monkeypatch: pytest.MonkeyPatch) -> None:
    tenant = seed.tenant("acme-retention")
    update_row(Tenant, tenant, settings={"receptionist": {"recording_retention_days": 1}})
    old = seed.call(
        tenant,
        status="completed",
        recording_url="https://api.twilio.com/2010-04-01/Accounts/AC1/Recordings/RE1.mp3",
        call_metadata={"recording_sid": RECORDING_SID, "recording_status": "completed"},
    )
    update_row(Call, old, transcript="old words", summary="old summary", created_at=utc_now() - timedelta(days=3))
    recent = seed.call(tenant, status="completed")
    update_row(Call, recent, transcript="fresh words")
    provider = FakeTwilio()
    provider.install(monkeypatch, lifecycle)

    run_db(lambda db: lifecycle.purge_artifacts_job(db, _job(tenant)))

    (purged,) = rows(Call, Call.id == old)
    assert purged.transcript is None
    assert purged.summary is None
    assert purged.recording_url is None
    assert "recording_sid" not in purged.call_metadata
    assert purged.call_metadata["artifacts_purged_at"]
    assert provider.recordings_deleted == [RECORDING_SID]
    (kept,) = rows(Call, Call.id == recent)
    assert kept.transcript == "fresh words"


def test_a_failed_provider_delete_keeps_the_local_copy_for_a_retry(seed: Seed, monkeypatch: pytest.MonkeyPatch) -> None:
    tenant = seed.tenant("acme-retention-retry")
    update_row(Tenant, tenant, settings={"receptionist": {"recording_retention_days": 1}})
    old = seed.call(
        tenant,
        status="completed",
        recording_url="https://api.twilio.com/2010-04-01/Accounts/AC1/Recordings/RE1.mp3",
        call_metadata={"recording_sid": RECORDING_SID},
    )
    update_row(Call, old, transcript="old words", created_at=utc_now() - timedelta(days=3))
    FakeTwilio(delete_error=RuntimeError("provider down")).install(monkeypatch, lifecycle)

    with pytest.raises(RuntimeError, match="provider down"):
        run_db(lambda db: lifecycle.purge_artifacts_job(db, _job(tenant)))

    (call,) = rows(Call, Call.id == old)
    assert call.transcript == "old words"
    assert call.recording_url is not None


def test_retention_does_nothing_for_an_unknown_workspace_or_when_nothing_is_due(seed: Seed) -> None:
    tenant = seed.tenant("acme-retention-none")

    run_db(lambda db: lifecycle.purge_artifacts_job(db, _job(uuid4())))
    run_db(lambda db: lifecycle.purge_artifacts_job(db, _job(tenant)))

    assert rows(Call) == []


def test_the_daily_retention_run_queues_one_purge_per_active_workspace(seed: Seed) -> None:
    active_a = seed.tenant("acme-daily-a")
    active_b = seed.tenant("acme-daily-b")
    inactive = seed.tenant("acme-daily-off")
    update_row(Tenant, inactive, is_active=False)
    now = utc_now()

    assert run_db(lambda db: lifecycle.enqueue_daily_retention(db, now)) == 2
    assert run_db(lambda db: lifecycle.enqueue_daily_retention(db, now)) == 2  # same day: the same jobs are reused

    purge_jobs = rows(BackgroundJob, BackgroundJob.kind == lifecycle.PURGE_JOB)
    assert len(purge_jobs) == 2
    assert {job.tenant_id for job in purge_jobs} == {active_a, active_b}


def test_the_call_jobs_are_registered_with_the_worker() -> None:
    assert {lifecycle.SUMMARY_JOB, lifecycle.PURGE_JOB} <= registered_kinds()
