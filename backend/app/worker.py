"""Background worker: runs due jobs from the durable queue and queues the daily retention runs.

Run as its own process with `python -m app.worker`. Several workers can run at once: a job is leased
to one worker at a time, and a lease that expires (a worker that died mid-job) is reclaimed by another.
"""

import asyncio
import logging
import os
import socket
from datetime import datetime, timedelta

from app.database import AsyncSessionLocal
from app.services import call_lifecycle  # noqa: F401 - importing registers the job kinds this worker runs
from app.services import campaigns  # noqa: F401 - registers the campaign send job
from app.services.integrations import jobs as integration_jobs  # noqa: F401 - registers the integration job kinds
from app.services.integrations.jobs import enqueue_due_crm_syncs
from app.services.automations import scheduler as automation_scheduler  # noqa: F401 - registers the automation job kinds
from app.services.call_lifecycle import enqueue_daily_retention
from app.services.clock import utc_now
from app.services.jobs import run_due_jobs

logger = logging.getLogger(__name__)

POLL_SECONDS = 5.0
BATCH_SIZE = 10
RETENTION_CHECK_EVERY = timedelta(hours=1)
CRM_SYNC_CHECK_EVERY = timedelta(hours=1)
SCHEDULE_CHECK_EVERY = automation_scheduler.SCHEDULE_CHECK_EVERY
WORKER_ID_MAX_LENGTH = 100


def worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"[:WORKER_ID_MAX_LENGTH]


async def run_forever(stop: asyncio.Event, *, poll_seconds: float = POLL_SECONDS) -> None:
    """Process due jobs until stop is set. Idle polling waits, so an empty queue costs one query per interval."""
    wid = worker_id()
    last_retention_check: datetime | None = None
    last_crm_check: datetime | None = None
    last_schedule_check: datetime | None = None
    logger.info("Worker %s started", wid)
    while not stop.is_set():
        now = utc_now()
        if last_retention_check is None or now - last_retention_check >= RETENTION_CHECK_EVERY:
            async with AsyncSessionLocal() as db:
                queued = await enqueue_daily_retention(db, now)
            logger.info("Queued retention checks for %d workspace(s)", queued)
            last_retention_check = now
        if last_crm_check is None or now - last_crm_check >= CRM_SYNC_CHECK_EVERY:
            async with AsyncSessionLocal() as db:
                queued_syncs = await enqueue_due_crm_syncs(db, now)
            if queued_syncs:
                logger.info("Queued %d CRM contact sync(s)", queued_syncs)
            last_crm_check = now
        if last_schedule_check is None or now - last_schedule_check >= SCHEDULE_CHECK_EVERY:
            async with AsyncSessionLocal() as db:
                fired = await automation_scheduler.fire_due_schedules(db, now)
            if fired:
                logger.info("Claimed %d scheduled automation slot(s)", fired)
            last_schedule_check = now
        async with AsyncSessionLocal() as db:
            outcomes = await run_due_jobs(db, worker_id=wid, limit=BATCH_SIZE, now=now)
        if outcomes:
            continue
        try:
            await asyncio.wait_for(stop.wait(), timeout=poll_seconds)
        except asyncio.TimeoutError:
            pass
    logger.info("Worker %s stopped", wid)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    async def runner() -> None:
        await run_forever(asyncio.Event())

    try:
        asyncio.run(runner())
    except KeyboardInterrupt:
        logger.info("Worker interrupted; leases of running jobs expire and the jobs are retried")


if __name__ == "__main__":
    main()
