"""System log viewer, platform audit viewer and backup status, with the backup report endpoint that jobs call."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.models.models import BackupRun, SystemLog
from tests.platform_support import (
    admin_get,
    admin_post,
    admin_put,
    make_platform_admin,
)
from tests.support import Seed, rows

REPORT_TOKEN = "backup-report-token-0123456789abcdef"


def admin_logs_for_component(component: str) -> list[SystemLog]:
    return rows(SystemLog, SystemLog.component == component)


@pytest.fixture
def report_token(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(settings, "BACKUP_REPORT_TOKEN", REPORT_TOKEN)
    return REPORT_TOKEN


def _report(kind: str = "database", status: str = "succeeded", started: datetime | None = None, **extra) -> dict:
    start = started or datetime.now(timezone.utc) - timedelta(hours=1)
    return {
        "kind": kind,
        "status": status,
        "started_at": start.isoformat(),
        "finished_at": (start + timedelta(minutes=10)).isoformat(),
        "size_bytes": 2048,
        "location": "s3://backups/nightly",
        **extra,
    }


def _post_report(client: TestClient, payload: dict, token: str | None = REPORT_TOKEN):
    headers = {"Authorization": f"Bearer {token}"} if token is not None else {}
    return client.post("/api/v1/platform/backups/report", json=payload, headers=headers)


# ---------- Backup report endpoint ----------

def test_the_report_endpoint_does_not_exist_until_a_token_is_configured(client: TestClient) -> None:
    response = _post_report(client, _report(), token=REPORT_TOKEN)

    assert response.status_code == 404


def test_the_report_endpoint_refuses_a_missing_or_wrong_token(client: TestClient, report_token: str) -> None:
    missing = _post_report(client, _report(), token=None)
    wrong = _post_report(client, _report(), token="not-the-token-but-long-enough-000000")

    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert rows(BackupRun) == []


def test_a_user_session_cannot_report_backups(client: TestClient, seed: Seed, report_token: str) -> None:
    owner = seed.owner("acme-dental")

    response = _post_report(client, _report(), token=owner["access_token"])

    assert response.status_code == 401


def test_a_successful_report_is_recorded_with_an_info_log_entry(client: TestClient, report_token: str) -> None:
    response = _post_report(client, _report(kind="database"))

    assert response.status_code == 201
    body = response.json()
    assert body["kind"] == "database"
    assert body["status"] == "succeeded"
    assert body["size_bytes"] == 2048
    logs = admin_logs_for_component("backup")
    assert [(entry.level, entry.message) for entry in logs] == [("info", "database backup succeeded")]


def test_a_failed_report_is_recorded_with_an_error_log_entry(client: TestClient, report_token: str) -> None:
    payload = _report(kind="files", status="failed", error_message="Disk full on backup target")

    response = _post_report(client, payload)

    assert response.status_code == 201
    logs = admin_logs_for_component("backup")
    assert [(entry.level, entry.message) for entry in logs] == [("error", "files backup failed")]
    assert logs[0].details["error"] == "Disk full on backup target"


def test_a_report_with_an_offset_time_is_stored_as_utc(client: TestClient, report_token: str) -> None:
    payload = _report(kind="database")
    payload["started_at"] = "2026-03-01T12:00:00+02:00"
    payload["finished_at"] = "2026-03-01T12:05:00+02:00"

    response = _post_report(client, payload)

    assert response.status_code == 201
    stored = rows(BackupRun)[0]
    assert stored.started_at == datetime(2026, 3, 1, 10, 0, 0)
    assert stored.finished_at == datetime(2026, 3, 1, 10, 5, 0)


@pytest.mark.parametrize(
    "changes",
    [
        {"kind": "tapes"},
        {"status": "unknown"},
        {"size_bytes": -1},
        {"finished_at": (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()},
        {"location": "x" * 501},
    ],
)
def test_an_invalid_report_is_rejected(client: TestClient, report_token: str, changes: dict) -> None:
    response = _post_report(client, _report(**changes))

    assert response.status_code == 422
    assert rows(BackupRun) == []


# ---------- Backup status ----------

def _status(client: TestClient, seed: Seed) -> dict:
    admin = make_platform_admin(seed)
    response = admin_get(client, admin, "/backups")
    assert response.status_code == 200
    return response.json()


def test_status_is_unknown_when_no_backup_has_ever_been_reported(client: TestClient, seed: Seed) -> None:
    body = _status(client, seed)

    assert body["health"] == "unknown"
    assert body["recent_runs"] == []
    assert body["max_age_hours"] == settings.BACKUP_MAX_AGE_HOURS
    assert {kind["kind"]: kind["required"] for kind in body["kinds"]} == {"database": True, "files": False}


def test_status_is_ok_when_the_database_backup_succeeded_within_the_allowed_age(
    client: TestClient, seed: Seed, report_token: str
) -> None:
    _post_report(client, _report(kind="database"))

    body = _status(client, seed)

    assert body["health"] == "ok"
    database = next(kind for kind in body["kinds"] if kind["kind"] == "database")
    assert database["last_success_at"] is not None
    assert database["latest_run"]["status"] == "succeeded"


def test_status_is_stale_when_the_last_success_is_older_than_the_allowed_age(
    client: TestClient, seed: Seed, report_token: str
) -> None:
    old = datetime.now(timezone.utc) - timedelta(hours=settings.BACKUP_MAX_AGE_HOURS + 4)
    _post_report(client, _report(kind="database", started=old))

    assert _status(client, seed)["health"] == "stale"


def test_status_is_failing_when_the_latest_run_of_a_kind_failed(
    client: TestClient, seed: Seed, report_token: str
) -> None:
    _post_report(client, _report(kind="database"))
    _post_report(
        client,
        _report(kind="database", status="failed", started=datetime.now(timezone.utc), error_message="Connection refused"),
    )

    body = _status(client, seed)

    assert body["health"] == "failing"
    database = next(kind for kind in body["kinds"] if kind["kind"] == "database")
    assert database["latest_run"]["status"] == "failed"
    assert database["last_success_at"] is not None


def test_status_is_stale_when_only_the_optional_files_backup_has_run_and_the_database_never_has(
    client: TestClient, seed: Seed, report_token: str
) -> None:
    _post_report(client, _report(kind="files"))

    assert _status(client, seed)["health"] == "stale"


def test_status_ignores_an_optional_files_backup_that_has_never_reported(
    client: TestClient, seed: Seed, report_token: str
) -> None:
    _post_report(client, _report(kind="database"))

    assert _status(client, seed)["health"] == "ok"


def test_status_is_stale_when_an_optional_files_backup_that_has_reported_is_out_of_date(
    client: TestClient, seed: Seed, report_token: str
) -> None:
    _post_report(client, _report(kind="database"))
    old = datetime.now(timezone.utc) - timedelta(hours=settings.BACKUP_MAX_AGE_HOURS + 2)
    _post_report(client, _report(kind="files", started=old))

    assert _status(client, seed)["health"] == "stale"


def test_the_allowed_age_is_read_from_settings(
    client: TestClient, seed: Seed, report_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "BACKUP_MAX_AGE_HOURS", 1)
    _post_report(client, _report(kind="database", started=datetime.now(timezone.utc) - timedelta(hours=3)))

    body = _status(client, seed)

    assert body["max_age_hours"] == 1
    assert body["health"] == "stale"


def test_status_lists_recent_runs_newest_first(client: TestClient, seed: Seed, report_token: str) -> None:
    now = datetime.now(timezone.utc)
    _post_report(client, _report(kind="database", started=now - timedelta(hours=5)))
    _post_report(client, _report(kind="files", started=now - timedelta(hours=2)))

    recent = _status(client, seed)["recent_runs"]

    assert [run["kind"] for run in recent] == ["files", "database"]


# ---------- System log viewer ----------

def _seed_logs(client: TestClient, seed: Seed, report_token: str) -> dict:
    """Two backup logs and one suspension log, so each filter has something to separate."""
    admin = make_platform_admin(seed)
    acme = seed.owner("acme-dental")
    _post_report(client, _report(kind="database"))
    _post_report(client, _report(kind="files", status="failed", error_message="Target unreachable"))
    admin_post(client, admin, f"/tenants/{acme['tenant_id']}/suspend", {"reason": "Chargeback review"})
    return {"admin": admin, "tenant_id": acme["tenant_id"]}


def test_system_log_lists_newest_first_with_a_total(client: TestClient, seed: Seed, report_token: str) -> None:
    context = _seed_logs(client, seed, report_token)

    response = admin_get(client, context["admin"], "/system-logs")

    body = response.json()
    assert response.status_code == 200
    assert body["total"] == 3
    assert body["items"][0]["component"] == "tenant.lifecycle"
    assert body["items"][-1]["message"] == "database backup succeeded"


def test_system_log_filters_by_level_component_tenant_and_text(client: TestClient, seed: Seed, report_token: str) -> None:
    context = _seed_logs(client, seed, report_token)
    admin = context["admin"]

    errors = admin_get(client, admin, "/system-logs", params={"level": "error"}).json()
    backups = admin_get(client, admin, "/system-logs", params={"component": "backup"}).json()
    tenant = admin_get(client, admin, "/system-logs", params={"tenant_id": str(context["tenant_id"])}).json()
    text = admin_get(client, admin, "/system-logs", params={"q": "FILES BACKUP"}).json()
    no_match = admin_get(client, admin, "/system-logs", params={"q": "%"}).json()

    assert [item["message"] for item in errors["items"]] == ["files backup failed"]
    assert {item["component"] for item in backups["items"]} == {"backup"}
    assert backups["total"] == 2
    assert [item["component"] for item in tenant["items"]] == ["tenant.lifecycle"]
    assert [item["message"] for item in text["items"]] == ["files backup failed"]
    assert no_match["total"] == 0


def test_system_log_filters_combine(client: TestClient, seed: Seed, report_token: str) -> None:
    context = _seed_logs(client, seed, report_token)

    combined = admin_get(
        client,
        context["admin"],
        "/system-logs",
        params={"level": "warning", "component": "backup"},
    ).json()

    assert combined["total"] == 0


def test_system_log_filters_by_time_window(client: TestClient, seed: Seed, report_token: str) -> None:
    context = _seed_logs(client, seed, report_token)
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()

    inside = admin_get(client, context["admin"], "/system-logs", params={"since": past, "until": future}).json()
    before = admin_get(client, context["admin"], "/system-logs", params={"until": past}).json()

    assert inside["total"] == 3
    assert before["total"] == 0


def test_system_log_rejects_an_empty_time_window_and_an_unknown_level(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    now = datetime.now(timezone.utc).isoformat()

    inverted = admin_get(client, admin, "/system-logs", params={"since": now, "until": now})
    unknown = admin_get(client, admin, "/system-logs", params={"level": "debug"})

    assert inverted.status_code == 422
    assert unknown.status_code == 422


def test_system_log_pages_through_results(client: TestClient, seed: Seed, report_token: str) -> None:
    context = _seed_logs(client, seed, report_token)

    page = admin_get(client, context["admin"], "/system-logs", params={"limit": 1, "offset": 1}).json()

    assert page["total"] == 3
    assert len(page["items"]) == 1
    assert page["items"][0]["message"] == "files backup failed"


# ---------- Platform audit viewer ----------

def test_platform_audit_lists_actions_with_the_actor_email(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    acme = seed.owner("acme-dental")
    admin_post(client, admin, f"/tenants/{acme['tenant_id']}/suspend", {"reason": "Fraud review"})

    response = admin_get(client, admin, "/audit-logs")

    body = response.json()
    assert response.status_code == 200
    assert body["total"] == 1
    entry = body["items"][0]
    assert entry["action"] == "tenant.suspended"
    assert entry["actor_email"] == admin.email
    assert entry["actor_user_id"] == str(admin.user_id)
    assert entry["tenant_id"] == str(acme["tenant_id"])
    assert entry["changes"]["reason"] == "Fraud review"
    assert entry["ip_address"] == "testclient"


def test_platform_audit_filters_by_action_tenant_actor_and_time(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    acme = seed.owner("acme-dental")
    globex = seed.owner("globex")
    admin_post(client, admin, f"/tenants/{acme['tenant_id']}/suspend", {"reason": "Fraud review"})
    admin_post(client, admin, f"/tenants/{globex['tenant_id']}/suspend", {"reason": "Dormant account"})
    admin_post(client, admin, f"/tenants/{acme['tenant_id']}/reactivate")
    now = datetime.now(timezone.utc)

    by_action = admin_get(client, admin, "/audit-logs", params={"action": "tenant.suspended"}).json()
    by_tenant = admin_get(client, admin, "/audit-logs", params={"tenant_id": str(acme["tenant_id"])}).json()
    by_actor = admin_get(client, admin, "/audit-logs", params={"actor_user_id": str(admin.user_id)}).json()
    window = admin_get(
        client,
        admin,
        "/audit-logs",
        params={"since": (now - timedelta(hours=1)).isoformat(), "until": (now + timedelta(hours=1)).isoformat()},
    ).json()

    assert by_action["total"] == 2
    assert {item["action"] for item in by_tenant["items"]} == {"tenant.suspended", "tenant.reactivated"}
    assert by_actor["total"] == 3
    assert window["total"] == 3


def test_platform_audit_records_feature_flag_and_plan_actions(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    tenant_id = seed.owner("acme-dental")["tenant_id"]
    admin_put(client, admin, "/feature-flags/new_checkout", {"is_enabled": True, "description": "Checkout v2"})
    admin_put(client, admin, f"/feature-flags/new_checkout/tenants/{tenant_id}", {"is_enabled": False})

    actions = [item["action"] for item in admin_get(client, admin, "/audit-logs").json()["items"]]

    assert set(actions) == {"feature_flag.created", "feature_flag.override_set"}
