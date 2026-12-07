"""Durable background jobs.

Jobs are rows in background_jobs. A worker claims due jobs with SELECT ... FOR UPDATE SKIP
LOCKED, so several workers can run without taking the same job. A job that fails is retried
with exponential backoff. After max_attempts it is dead-lettered and kept for inspection.
Work that must run once is enqueued with an idempotency key, so repeated webhooks or retries
produce one job.
"""

import logging
from datetime import timedelta
from typing import Awaitable, Callable
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import BackgroundJob, JobStatusEnum
from app.services.clock import utc_now

logger = logging.getLogger(__name__)

LEASE_SECONDS = 300
BASE_BACKOFF_SECONDS = 30
MAX_BACKOFF_SECONDS = 3600
MAX_ERROR_CHARACTERS = 500

JobHandler = Callable[[AsyncSession, BackgroundJob], Awaitable[None]]
_handlers: dict[str, JobHandler] = {}


class UnknownJobKindError(LookupError):
    """A job was queued for a kind that no handler is registered for."""


def register_job(kind: str, handler: JobHandler) -> None:
    if kind in _handlers:
        raise ValueError(f"Job kind is already registered: {kind}")
    _handlers[kind] = handler


def registered_kinds() -> frozenset[str]:
    return frozenset(_handlers)


def backoff_seconds(attempt: int) -> int:
    """Delay before the next try after `attempt` failed attempts."""
    return min(MAX_BACKOFF_SECONDS, BASE_BACKOFF_SECONDS * (2 ** max(attempt - 1, 0)))


async def _find_by_key(db: AsyncSession, idempotency_key: str) -> BackgroundJob | None:
    result = await db.execute(
        select(BackgroundJob).where(BackgroundJob.idempotency_key == idempotency_key)
    )
    return result.scalar_one_or_none()


async def enqueue_job(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    kind: str,
    payload: dict,
    idempotency_key: str,
    run_after=None,
    max_attempts: int = 5,
) -> BackgroundJob:
    """Queue a job. If a job with the same idempotency key exists, that job is returned instead."""
    existing = await _find_by_key(db, idempotency_key)
    if existing is not None:
        return existing
    job = BackgroundJob(
        id=uuid4(),
        tenant_id=tenant_id,
        kind=kind,
        payload=payload,
        status=JobStatusEnum.QUEUED,
        attempts=0,
        max_attempts=max_attempts,
        run_after=run_after or utc_now(),
        idempotency_key=idempotency_key,
    )
    db.add(job)
    try:
        await db.commit()
    except IntegrityError:
        # A concurrent request queued the same key first. Return that job.
        await db.rollback()
        existing = await _find_by_key(db, idempotency_key)
        if existing is None:
            raise
        return existing
    await db.refresh(job)
    return job


def stage_job(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    kind: str,
    payload: dict,
    idempotency_key: str,
    run_after=None,
    max_attempts: int = 5,
) -> BackgroundJob:
    """Add a job to the caller's transaction without committing it.

    A domain change and the jobs it causes commit together, so neither exists without the other.
    The caller must choose a key that cannot repeat; this helper does not look for an existing job.
    """
    job = BackgroundJob(
        id=uuid4(),
        tenant_id=tenant_id,
        kind=kind,
        payload=payload,
        status=JobStatusEnum.QUEUED,
        attempts=0,
        max_attempts=max_attempts,
        run_after=run_after or utc_now(),
        idempotency_key=idempotency_key,
    )
    db.add(job)
    return job


async def _claim(db: AsyncSession, worker_id: str, limit: int, now) -> list[UUID]:
    """Lease up to `limit` due jobs to this worker and return their IDs."""
    # A worker that died mid-job leaves a lease behind. Expired leases go back to the queue.
    await db.execute(
        update(BackgroundJob)
        .where(BackgroundJob.status == JobStatusEnum.RUNNING, BackgroundJob.locked_until < now)
        .values(status=JobStatusEnum.QUEUED, locked_by=None, locked_until=None)
    )
    result = await db.execute(
        select(BackgroundJob)
        .where(BackgroundJob.status == JobStatusEnum.QUEUED, BackgroundJob.run_after <= now)
        .order_by(BackgroundJob.run_after)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    jobs = list(result.scalars().all())
    job_ids = [job.id for job in jobs]
    for job in jobs:
        job.status = JobStatusEnum.RUNNING
        job.attempts += 1
        job.locked_by = worker_id
        job.locked_until = now + timedelta(seconds=LEASE_SECONDS)
    await db.commit()
    return job_ids


async def run_due_jobs(
    db: AsyncSession,
    *,
    worker_id: str,
    limit: int = 10,
    now=None,
) -> list[tuple[UUID, str]]:
    """Claim and run up to `limit` due jobs. Returns (job id, outcome) pairs."""
    moment = now or utc_now()
    job_ids = await _claim(db, worker_id, limit, moment)
    outcomes: list[tuple[UUID, str]] = []
    for job_id in job_ids:
        outcomes.append((job_id, await _execute(db, job_id, moment)))
    return outcomes


async def _execute(db: AsyncSession, job_id: UUID, now) -> str:
    """Run one claimed job. The handler's work and the outcome are committed in separate steps."""
    job = await db.get(BackgroundJob, job_id)
    kind = job.kind
    attempts = job.attempts
    max_attempts = job.max_attempts
    try:
        handler = _handlers.get(kind)
        if handler is None:
            raise UnknownJobKindError(f"No handler is registered for job kind {kind}")
        await handler(db, job)
    except Exception as exc:  # noqa: BLE001 - every failure is recorded, then retried or dead-lettered
        message = f"{type(exc).__name__}: {exc}"[:MAX_ERROR_CHARACTERS]
        await db.rollback()
        logger.warning("Job %s (%s) failed on attempt %s: %s", job_id, kind, attempts, message)
        job = await db.get(BackgroundJob, job_id)
        job.last_error = message
        job.locked_by = None
        job.locked_until = None
        if attempts >= max_attempts:
            job.status = JobStatusEnum.DEAD
            job.completed_at = now
            outcome = JobStatusEnum.DEAD
        else:
            job.status = JobStatusEnum.QUEUED
            job.run_after = now + timedelta(seconds=backoff_seconds(attempts))
            outcome = JobStatusEnum.QUEUED
        await db.commit()
        return outcome

    job.status = JobStatusEnum.SUCCEEDED
    job.completed_at = now
    job.locked_by = None
    job.locked_until = None
    job.last_error = None
    await db.commit()
    return JobStatusEnum.SUCCEEDED


def stage_job(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    kind: str,
    payload: dict,
    idempotency_key: str,
    run_after=None,
    max_attempts: int = 5,
) -> BackgroundJob:
    """Add a job to the caller's transaction without committing it.

    Use this when the job must commit together with the change that made it necessary. The caller
    commits. The key must be unique by construction (a fresh UUID), because a duplicate key here
    fails the caller's commit instead of returning the existing job the way enqueue_job does.
    """
    job = BackgroundJob(
        id=uuid4(),
        tenant_id=tenant_id,
        kind=kind,
        payload=payload,
        status=JobStatusEnum.QUEUED,
        attempts=0,
        max_attempts=max_attempts,
        run_after=run_after or utc_now(),
        idempotency_key=idempotency_key,
    )
    db.add(job)
    return job
