"""Scheduled rules: a due slot is claimed once, the fire job reaches each matching contact once, the segment is read
in pages, and nothing fires when the rule or the module is off. The worker loop is run for real at the end."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app import worker
from app.config import settings
from app.models.models import Automation, AutomationRun, BackgroundJob, Contact, Task
from app.services.automations import scheduler
from app.services.automations.scheduler import FIRE_JOB_KIND, fire_due_schedules, fire_schedule
from app.services.clock import utc_now
from app.services.jobs import run_due_jobs
from tests.support import ASYNC_TEST_URL, Seed, rows, run_db, update_row
from tests.test_messaging_api import _h


def _schedule(client: TestClient, headers: dict, *, conditions: list | None = None, is_active: bool = True) -> dict:
    body = {
        "name": "Weekly check-in",
        "trigger": "schedule.recurring",
        "trigger_config": {"frequency": "hourly", "segment": {"tag": "vip"}},
        "actions": [{"type": "create_task", "title": "Check in with {{contact.first_name}}"}],
        "is_active": is_active,
    }
    if conditions is not None:
        body["conditions"] = conditions
    response = client.post("/api/v1/automations", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _contact(client: TestClient, headers: dict, name: str, tags: list[str]) -> str:
    response = client.post("/api/v1/contacts", json={"first_name": name, "tags": tags}, headers=headers)
    assert response.status_code in (200, 201), response.text
    return response.json()["id"]


def _due(rule_id: str) -> None:
    update_row(Automation, UUID(rule_id), next_run_at=utc_now() - timedelta(minutes=1))


def _fire_now() -> int:
    async def work(db):
        return await fire_due_schedules(db, utc_now())

    return run_db(work)


def _run_jobs(hours: int = 1) -> None:
    async def work(db):
        return await run_due_jobs(db, worker_id="scheduler-test", limit=100, now=utc_now() + timedelta(hours=hours))

    run_db(work)


def _fire_jobs(tenant_id: UUID) -> list[BackgroundJob]:
    return rows(BackgroundJob, BackgroundJob.kind == FIRE_JOB_KIND, BackgroundJob.tenant_id == tenant_id)


def _runs(tenant_id: UUID, rule_id: str) -> list[AutomationRun]:
    return rows(AutomationRun, AutomationRun.tenant_id == tenant_id, AutomationRun.automation_id == UUID(rule_id))


def _fire_job_for(rule_id: str, tenant_id: UUID, slot: str) -> None:
    """Run a fire job directly, as the worker would, so the same slot can be fired twice."""
    job = SimpleNamespace(tenant_id=tenant_id, payload={"automation_id": rule_id, "slot": slot})

    async def work(db):
        await fire_schedule(db, job)

    run_db(work)


def test_a_due_rule_claims_its_slot_once_and_stages_one_fire_job(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("sch-claim")
    rule = _schedule(client, _h(owner["access_token"]))
    _due(rule["id"])

    assert _fire_now() == 1

    (stored,) = rows(Automation, Automation.id == UUID(rule["id"]))
    assert stored.next_run_at > utc_now()
    (job,) = _fire_jobs(owner["tenant_id"])
    assert job.status == "queued"
    assert job.payload["automation_id"] == rule["id"]
    assert _fire_now() == 0


def test_a_rule_that_is_not_due_or_is_paused_is_not_claimed(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("sch-idle")
    headers = _h(owner["access_token"])
    _schedule(client, headers)
    _schedule(client, headers, is_active=False)

    assert _fire_now() == 0
    assert _fire_jobs(owner["tenant_id"]) == []


def test_the_fire_job_creates_one_run_per_matching_contact_and_each_run_acts(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("sch-fire")
    headers = _h(owner["access_token"])
    rule = _schedule(client, headers)
    ada = _contact(client, headers, "Ada", ["vip"])
    grace = _contact(client, headers, "Grace", ["vip"])
    _contact(client, headers, "Linus", ["other"])
    _due(rule["id"])
    _fire_now()

    _run_jobs()
    _run_jobs(hours=2)

    runs = _runs(owner["tenant_id"], rule["id"])
    assert {str(run.contact_id) for run in runs} == {ada, grace}
    assert all(run.status == "succeeded" for run in runs)
    titles = sorted(task.title for task in rows(Task, Task.tenant_id == owner["tenant_id"]))
    assert titles == ["Check in with Ada", "Check in with Grace"]


def test_firing_the_same_slot_twice_creates_no_duplicate_runs(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("sch-dedupe")
    headers = _h(owner["access_token"])
    rule = _schedule(client, headers)
    _contact(client, headers, "Ada", ["vip"])
    _contact(client, headers, "Grace", ["vip"])
    _due(rule["id"])
    _fire_now()
    (job,) = _fire_jobs(owner["tenant_id"])
    slot = job.payload["slot"]

    _fire_job_for(rule["id"], owner["tenant_id"], slot)
    _fire_job_for(rule["id"], owner["tenant_id"], slot)

    assert len(_runs(owner["tenant_id"], rule["id"])) == 2


def test_a_segment_larger_than_one_page_is_read_to_the_end(
    client: TestClient, seed: Seed, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = seed.owner("sch-pages")
    headers = _h(owner["access_token"])
    rule = _schedule(client, headers)
    for name in ("Ada", "Grace", "Linus", "Margaret", "Alan"):
        _contact(client, headers, name, ["vip"])
    monkeypatch.setattr(scheduler, "FIRE_PAGE_SIZE", 2)
    _due(rule["id"])
    _fire_now()

    _run_jobs()

    assert len(_runs(owner["tenant_id"], rule["id"])) == 5


def test_each_contact_must_meet_the_rule_conditions_to_get_a_run(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("sch-conditions")
    headers = _h(owner["access_token"])
    rule = _schedule(
        client,
        headers,
        conditions=[{"field": "contact.priority", "operator": "eq", "value": "high"}],
    )
    ada = _contact(client, headers, "Ada", ["vip"])
    grace = _contact(client, headers, "Grace", ["vip"])
    update_row(Contact, UUID(ada), priority="high")
    update_row(Contact, UUID(grace), priority="low")
    _due(rule["id"])
    _fire_now()

    _run_jobs()

    runs = _runs(owner["tenant_id"], rule["id"])
    assert [str(run.contact_id) for run in runs] == [ada]


def test_a_rule_disabled_after_its_slot_was_claimed_creates_no_runs(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("sch-disabled")
    headers = _h(owner["access_token"])
    rule = _schedule(client, headers)
    _contact(client, headers, "Ada", ["vip"])
    _due(rule["id"])
    _fire_now()
    assert client.patch(f"/api/v1/automations/{rule['id']}", json={"is_active": False}, headers=headers).status_code == 200

    _run_jobs()

    assert _runs(owner["tenant_id"], rule["id"]) == []
    assert [job.status for job in _fire_jobs(owner["tenant_id"])] == ["succeeded"]


def test_a_fire_job_for_a_missing_or_another_workspaces_rule_does_nothing(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("sch-foreign-a")
    other = seed.owner("sch-foreign-b")
    other_headers = _h(other["access_token"])
    foreign = _schedule(client, other_headers)
    _contact(client, other_headers, "Grace", ["vip"])
    slot = "2026-12-04T09:00:00"

    _fire_job_for(str(uuid4()), owner["tenant_id"], slot)
    _fire_job_for(foreign["id"], owner["tenant_id"], slot)

    assert _runs(other["tenant_id"], foreign["id"]) == []
    assert _runs(owner["tenant_id"], foreign["id"]) == []


def test_with_the_module_off_no_slot_is_claimed(client: TestClient, seed: Seed, monkeypatch: pytest.MonkeyPatch) -> None:
    owner = seed.owner("sch-module-off")
    rule = _schedule(client, _h(owner["access_token"]))
    _due(rule["id"])
    monkeypatch.setattr(settings, "AUTOMATIONS_MODULE_ENABLED", False)

    assert _fire_now() == 0
    assert _fire_jobs(owner["tenant_id"]) == []


def test_the_worker_loop_claims_a_due_slot_and_runs_the_rule_to_its_task(
    client: TestClient, seed: Seed, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = seed.owner("sch-worker")
    headers = _h(owner["access_token"])
    rule = _schedule(client, headers)
    _contact(client, headers, "Ada", ["vip"])
    _due(rule["id"])

    async def scenario() -> list[str]:
        engine = create_async_engine(ASYNC_TEST_URL, poolclass=NullPool)
        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        monkeypatch.setattr(worker, "AsyncSessionLocal", factory)
        try:
            stop = asyncio.Event()
            task = asyncio.create_task(worker.run_forever(stop, poll_seconds=0.05))
            titles: list[str] = []
            for _ in range(400):
                await asyncio.sleep(0.05)
                async with factory() as db:
                    titles = list((await db.execute(select(Task.title).where(Task.tenant_id == owner["tenant_id"]))).scalars().all())
                if titles:
                    break
            stop.set()
            await asyncio.wait_for(task, timeout=10)
            return titles
        finally:
            await engine.dispose()

    assert asyncio.run(scenario()) == ["Check in with Ada"]
    (stored,) = rows(Automation, Automation.id == UUID(rule["id"]))
    assert stored.next_run_at > utc_now()
