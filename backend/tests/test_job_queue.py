"""Durable job queue and worker loop: idempotent enqueue, leases, backoff, dead letters and a clean stop."""

import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app import worker
from app.models.models import BackgroundJob
from app.services.clock import utc_now
from app.services.jobs import (
    BASE_BACKOFF_SECONDS,
    LEASE_SECONDS,
    MAX_BACKOFF_SECONDS,
    backoff_seconds,
    enqueue_job,
    register_job,
    registered_kinds,
    run_due_jobs,
)
from tests.support import ASYNC_TEST_URL, Seed, rows, run_db, update_row

OK_KIND = "queue-test.ok"
FAIL_KIND = "queue-test.fail"
LONG_KIND = "queue-test.long"
completed: list[str] = []


async def _succeed(db, job) -> None:
    completed.append(str(job.id))


async def _fail(db, job) -> None:
    raise RuntimeError("the provider is down")


async def _fail_long(db, job) -> None:
    raise ValueError("x" * 1000)


for _kind, _handler in ((OK_KIND, _succeed), (FAIL_KIND, _fail), (LONG_KIND, _fail_long)):
    if _kind not in registered_kinds():
        register_job(_kind, _handler)


def _enqueue(tenant_id, kind: str, *, max_attempts: int = 5, run_after=None, key: str | None = None):
    async def work(db):
        job = await enqueue_job(
            db,
            tenant_id=tenant_id,
            kind=kind,
            payload={},
            idempotency_key=key or f"queue-{uuid4()}",
            run_after=run_after,
            max_attempts=max_attempts,
        )
        return job.id

    return run_db(work)


def _run(*, now=None, limit: int = 10, worker_id: str = "test-worker"):
    async def work(db):
        return await run_due_jobs(db, worker_id=worker_id, limit=limit, now=now or utc_now())

    return run_db(work)


def _job(job_id) -> BackgroundJob:
    (job,) = rows(BackgroundJob, BackgroundJob.id == job_id)
    return job


def test_backoff_doubles_with_each_attempt_and_is_capped() -> None:
    assert [backoff_seconds(attempt) for attempt in (1, 2, 3)] == [30, 60, 120]
    assert backoff_seconds(0) == BASE_BACKOFF_SECONDS
    assert backoff_seconds(50) == MAX_BACKOFF_SECONDS


def test_a_kind_can_only_be_registered_once() -> None:
    with pytest.raises(ValueError, match="already registered"):
        register_job(OK_KIND, _succeed)
    assert OK_KIND in registered_kinds()


def test_enqueuing_with_the_same_key_returns_the_existing_job(seed: Seed) -> None:
    tenant = seed.tenant("acme-queue-key")
    key = f"same-{uuid4()}"

    first = _enqueue(tenant, OK_KIND, key=key)
    second = _enqueue(tenant, OK_KIND, key=key)

    assert first == second
    assert len(rows(BackgroundJob, BackgroundJob.idempotency_key == key)) == 1


def test_a_due_job_runs_once_and_is_marked_succeeded(seed: Seed) -> None:
    tenant = seed.tenant("acme-queue-ok")
    job_id = _enqueue(tenant, OK_KIND)
    completed.clear()

    outcomes = _run()

    assert outcomes == [(job_id, "succeeded")]
    assert completed == [str(job_id)]
    job = _job(job_id)
    assert job.status == "succeeded"
    assert job.attempts == 1
    assert job.completed_at is not None
    assert job.last_error is None
    assert _run() == []  # nothing is left due, so nothing runs twice


def test_a_failing_job_is_retried_with_backoff_then_dead_lettered(seed: Seed) -> None:
    tenant = seed.tenant("acme-queue-fail")
    job_id = _enqueue(tenant, FAIL_KIND, max_attempts=2)
    first_try = utc_now()

    assert _run(now=first_try) == [(job_id, "queued")]
    job = _job(job_id)
    assert job.status == "queued"
    assert job.attempts == 1
    assert job.run_after >= first_try + timedelta(seconds=BASE_BACKOFF_SECONDS)
    assert "the provider is down" in job.last_error

    assert _run(now=first_try + timedelta(seconds=BASE_BACKOFF_SECONDS - 1)) == []  # not due yet

    assert _run(now=first_try + timedelta(seconds=BASE_BACKOFF_SECONDS + 1)) == [(job_id, "dead")]
    job = _job(job_id)
    assert job.status == "dead"
    assert job.attempts == 2
    assert job.completed_at is not None


def test_a_job_of_an_unknown_kind_is_recorded_as_a_failure(seed: Seed) -> None:
    tenant = seed.tenant("acme-queue-unknown")
    job_id = _enqueue(tenant, "queue-test.never-registered", max_attempts=1)

    assert _run() == [(job_id, "dead")]
    assert _job(job_id).last_error.startswith("UnknownJobKindError")


def test_error_messages_are_kept_to_a_bounded_length(seed: Seed) -> None:
    tenant = seed.tenant("acme-queue-long")
    job_id = _enqueue(tenant, LONG_KIND, max_attempts=1)

    _run()

    assert len(_job(job_id).last_error) <= 500


def test_only_due_jobs_are_claimed_and_the_batch_size_is_respected(seed: Seed) -> None:
    tenant = seed.tenant("acme-queue-batch")
    _enqueue(tenant, OK_KIND, run_after=utc_now() + timedelta(hours=1))
    for _ in range(3):
        _enqueue(tenant, OK_KIND)

    assert len(_run(limit=2)) == 2
    assert len(_run(limit=10)) == 1
    still_queued = rows(BackgroundJob, BackgroundJob.tenant_id == tenant, BackgroundJob.status == "queued")
    assert len(still_queued) == 1


def test_an_expired_lease_is_reclaimed_but_a_live_lease_is_not(seed: Seed) -> None:
    tenant = seed.tenant("acme-queue-lease")
    abandoned = _enqueue(tenant, OK_KIND)
    held = _enqueue(tenant, OK_KIND)
    now = utc_now()
    update_row(
        BackgroundJob,
        abandoned,
        status="running",
        locked_by="crashed-worker",
        locked_until=now - timedelta(minutes=1),
        attempts=1,
    )
    update_row(
        BackgroundJob,
        held,
        status="running",
        locked_by="busy-worker",
        locked_until=now + timedelta(seconds=LEASE_SECONDS),
        attempts=1,
    )

    outcomes = _run(now=now, worker_id="rescuer")

    assert outcomes == [(abandoned, "succeeded")]
    assert _job(held).status == "running"


def test_the_worker_loop_runs_due_work_and_stops_when_asked(seed: Seed, monkeypatch: pytest.MonkeyPatch) -> None:
    tenant = seed.tenant("acme-worker-loop")

    async def scenario() -> str:
        engine = create_async_engine(ASYNC_TEST_URL, poolclass=NullPool)
        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        monkeypatch.setattr(worker, "AsyncSessionLocal", factory)
        try:
            async with factory() as db:
                job = await enqueue_job(
                    db,
                    tenant_id=tenant,
                    kind=OK_KIND,
                    payload={},
                    idempotency_key=f"loop-{uuid4()}",
                )
            stop = asyncio.Event()
            task = asyncio.create_task(worker.run_forever(stop, poll_seconds=0.05))
            status = "queued"
            for _ in range(200):
                await asyncio.sleep(0.05)
                async with factory() as db:
                    status = (await db.get(BackgroundJob, job.id)).status
                if status == "succeeded":
                    break
            stop.set()
            await asyncio.wait_for(task, timeout=5)
            return status
        finally:
            await engine.dispose()

    assert asyncio.run(scenario()) == "succeeded"


def test_the_worker_entry_point_ends_cleanly_when_interrupted(monkeypatch: pytest.MonkeyPatch) -> None:
    async def interrupted(stop, **_options) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(worker, "run_forever", interrupted)

    worker.main()


def test_worker_ids_name_the_process_and_fit_the_column() -> None:
    identifier = worker.worker_id()

    assert ":" in identifier
    assert len(identifier) <= 100
