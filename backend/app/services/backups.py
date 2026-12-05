"""Backup runs. Backup jobs run outside this app and report each run here.

Health is evaluated from the reported runs:
- unknown: no run has ever been reported.
- failing: the latest run of some kind failed.
- stale: a required kind has no successful run within the allowed age, or an optional kind that has reported
  has no successful run within it.
- ok: none of the above.

The database kind is required. The files kind is evaluated only once a job reports it, so a deployment that
never backs up files is not reported as stale.
"""

from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import BackupRun
from app.schemas.platform import BACKUP_KINDS, BackupReport
from app.services.clock import utc_now
from app.services.system_logs import add_system_log

REQUIRED_BACKUP_KINDS = ("database",)
RECENT_RUN_LIMIT = 20


async def record_backup_run(db: AsyncSession, report: BackupReport) -> BackupRun:
    run = BackupRun(
        id=uuid4(),
        kind=report.kind,
        status=report.status,
        started_at=report.started_at,
        finished_at=report.finished_at,
        size_bytes=report.size_bytes,
        location=report.location,
        error_message=report.error_message,
        created_at=utc_now(),
    )
    db.add(run)
    if report.status == "failed":
        add_system_log(
            db,
            level="error",
            component="backup",
            message=f"{report.kind} backup failed",
            details={"run_id": str(run.id), "kind": report.kind, "error": report.error_message},
        )
    else:
        add_system_log(
            db,
            level="info",
            component="backup",
            message=f"{report.kind} backup succeeded",
            details={"run_id": str(run.id), "kind": report.kind, "size_bytes": report.size_bytes},
        )
    await db.commit()
    return run


async def _latest_run(db: AsyncSession, kind: str, only_success: bool) -> BackupRun | None:
    stmt = select(BackupRun).where(BackupRun.kind == kind)
    if only_success:
        stmt = stmt.where(BackupRun.status == "succeeded")
    stmt = stmt.order_by(BackupRun.started_at.desc(), BackupRun.id).limit(1)
    return (await db.execute(stmt)).scalar_one_or_none()


def _health(
    *,
    latest: dict[str, BackupRun | None],
    last_success: dict[str, BackupRun | None],
    cutoff: datetime,
) -> str:
    if all(run is None for run in latest.values()):
        return "unknown"
    if any(run is not None and run.status == "failed" for run in latest.values()):
        return "failing"
    for kind in BACKUP_KINDS:
        required = kind in REQUIRED_BACKUP_KINDS
        has_reported = latest[kind] is not None
        if not required and not has_reported:
            continue
        success = last_success[kind]
        if success is None or success.started_at < cutoff:
            return "stale"
    return "ok"


async def backup_status(db: AsyncSession, *, now: datetime, max_age_hours: int) -> dict:
    latest: dict[str, BackupRun | None] = {}
    last_success: dict[str, BackupRun | None] = {}
    for kind in BACKUP_KINDS:
        latest[kind] = await _latest_run(db, kind, only_success=False)
        last_success[kind] = await _latest_run(db, kind, only_success=True)

    recent = (
        await db.execute(
            select(BackupRun)
            .order_by(BackupRun.started_at.desc(), BackupRun.id)
            .limit(RECENT_RUN_LIMIT)
        )
    ).scalars().all()

    cutoff = now - timedelta(hours=max_age_hours)
    return {
        "health": _health(latest=latest, last_success=last_success, cutoff=cutoff),
        "max_age_hours": max_age_hours,
        "kinds": [
            {
                "kind": kind,
                "required": kind in REQUIRED_BACKUP_KINDS,
                "last_success_at": (run.started_at if (run := last_success[kind]) is not None else None),
                "latest_run": latest[kind],
            }
            for kind in BACKUP_KINDS
        ],
        "recent_runs": list(recent),
    }
