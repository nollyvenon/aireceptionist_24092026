"""Event firing and run execution.

emit_event runs inside the transaction of the change that caused the event. It adds one run per
active rule for that trigger, and each matching run's job, so a rule fires exactly when its change
commits and not otherwise. A run whose conditions do not hold is still logged, as skipped, so the
log shows why a rule did not act.

run_automation is the job handler that executes a run. Steps run in order. Each step's work and its
outcome are committed before the next step starts. A failed step is retried with the job queue's
backoff, and the steps that already succeeded are not repeated. A run whose last attempt fails is
marked failed and the job completes, so the failure stays in the log.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    Automation,
    AutomationRun,
    AutomationRunStatusEnum,
    AutomationStepStatusEnum,
    BackgroundJob,
    Call,
    Contact,
    Deal,
    Lead,
)
from app.services.automations import catalog
from app.services.automations.conditions import conditions_match
from app.services.automations.steps import RetryableStepError, StepContext
from app.services.clock import utc_now
from app.services.jobs import register_job, stage_job

logger = logging.getLogger(__name__)

RUN_JOB_KIND = "automation.run"
AUTOMATION_MAX_ATTEMPTS = 4
MAX_ERROR_CHARACTERS = 500
MAX_REASON_CHARACTERS = 255
CONDITIONS_NOT_MET = "The conditions were not met"
RULE_DISABLED = "The rule was disabled before this run started"
RULE_DELETED = "The rule was deleted before this run started"
ACTION_STEP_DONE = frozenset(AutomationStepStatusEnum.DONE)


def contact_snapshot(contact: Contact) -> dict[str, Any]:
    return {
        "first_name": contact.first_name,
        "last_name": contact.last_name,
        "email": contact.email,
        "phone": contact.phone,
        "lead_status": contact.lead_status,
        "priority": contact.priority,
        "source": contact.source,
        "lead_score": contact.lead_score,
        "tags": list(contact.tags or []),
    }


def lead_snapshot(lead: Lead) -> dict[str, Any]:
    score = lead.score_override if lead.score_override is not None else lead.score
    return {
        "first_name": lead.first_name,
        "last_name": lead.last_name,
        "email": lead.email,
        "phone": lead.phone,
        "company_name": lead.company_name,
        "source": lead.source,
        "status": lead.status,
        "score": score,
    }


def call_snapshot(call: Call) -> dict[str, Any]:
    return {
        "status": call.status,
        "direction": call.direction,
        "duration_seconds": call.duration_seconds,
        "from_number": call.from_number,
        "to_number": call.to_number,
    }


def deal_snapshot(deal: Deal, from_stage: str | None) -> dict[str, Any]:
    # Stored as text so the snapshot is JSON. Conditions read it as a number, merge fields show two decimals.
    amount = f"{deal.amount:.2f}" if deal.amount is not None else None
    return {
        "title": deal.title,
        "stage_key": deal.stage_key,
        "from_stage": from_stage,
        "status": deal.status,
        "amount": amount,
        "currency": deal.currency,
    }


def _pending_steps(actions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "index": index,
            "action": action["type"],
            "status": AutomationStepStatusEnum.PENDING,
            "attempts": 0,
            "detail": None,
            "error": None,
            "at": None,
        }
        for index, action in enumerate(actions)
    ]


def new_run(
    *,
    tenant_id: UUID,
    rule: Automation,
    dedupe_key: str,
    subject_type: str,
    subject_id: UUID | None,
    contact_id: UUID | None,
    context: dict[str, Any],
    matched: bool,
    moment: datetime,
) -> AutomationRun:
    """A run for one rule firing. A matched run starts queued with pending steps. An unmatched run is skipped."""
    actions = list(rule.actions or [])
    return AutomationRun(
        id=uuid4(),
        tenant_id=tenant_id,
        automation_id=rule.id,
        automation_name=rule.name[:255],
        trigger=rule.trigger,
        dedupe_key=dedupe_key,
        subject_type=subject_type,
        subject_id=subject_id,
        contact_id=contact_id,
        status=AutomationRunStatusEnum.QUEUED if matched else AutomationRunStatusEnum.SKIPPED,
        reason=None if matched else CONDITIONS_NOT_MET,
        context=context,
        actions=actions,
        steps=_pending_steps(actions) if matched else [],
        attempts=0,
        manual_retries=0,
        created_at=moment,
        updated_at=moment,
        completed_at=None if matched else moment,
    )


def stage_run_job(db: AsyncSession, run: AutomationRun, attempt_key: int = 0) -> BackgroundJob:
    """Queue the job that executes a run. attempt_key changes for each manual retry, so each retry is a new job."""
    return stage_job(
        db,
        tenant_id=run.tenant_id,
        kind=RUN_JOB_KIND,
        payload={"run_id": str(run.id)},
        idempotency_key=f"automation-run:{run.id}:{attempt_key}",
        max_attempts=AUTOMATION_MAX_ATTEMPTS,
    )


async def emit_event(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    trigger: str,
    subject_id: UUID,
    snapshot: dict[str, dict[str, Any]],
    contact_id: UUID | None,
    moment: datetime,
    owner_id: UUID | None = None,
) -> list[AutomationRun]:
    """Fire the tenant's active rules for one event. The caller commits the runs with its own change.

    `snapshot` holds the subject's fields under the subject's name, for example {"deal": {...}}.
    Returns the runs created, matched or skipped. Nothing is created when the automation module is off.
    """
    if not catalog.automations_enabled():
        return []
    spec = catalog.TRIGGERS[trigger]
    result = await db.execute(
        select(Automation)
        .where(
            Automation.tenant_id == tenant_id,
            Automation.trigger == trigger,
            Automation.is_active.is_(True),
        )
        .order_by(Automation.created_at, Automation.id)
    )
    rules = list(result.scalars().all())
    if not rules:
        return []
    event_id = uuid4()
    context: dict[str, Any] = {**snapshot, "owner_id": str(owner_id) if owner_id is not None else None}
    runs: list[AutomationRun] = []
    for rule in rules:
        matched = conditions_match(rule.conditions or [], snapshot)
        run = new_run(
            tenant_id=tenant_id,
            rule=rule,
            dedupe_key=f"event:{event_id}:{rule.id}",
            subject_type=spec.subject,
            subject_id=subject_id,
            contact_id=contact_id,
            context=context,
            matched=matched,
            moment=moment,
        )
        db.add(run)
        if matched:
            stage_run_job(db, run)
            rule.executions = (rule.executions or 0) + 1
            rule.last_executed = moment
        runs.append(run)
    return runs


async def _load_contact(db: AsyncSession, tenant_id: UUID, contact_id: UUID | None) -> Contact | None:
    if contact_id is None:
        return None
    contact = await db.get(Contact, contact_id)
    if contact is None or contact.tenant_id != tenant_id:
        return None
    return contact


async def _record_success(
    db: AsyncSession, run_id: UUID, index: int, status: str, detail: str, moment: datetime
) -> None:
    run = await db.get(AutomationRun, run_id)
    steps = [dict(step) for step in run.steps]
    step = steps[index]
    steps[index] = {
        **step,
        "status": status,
        "attempts": step["attempts"] + 1,
        "detail": detail,
        "error": None,
        "at": moment.isoformat(),
    }
    run.steps = steps
    run.last_error = None
    await db.commit()


async def _record_failure(
    db: AsyncSession,
    run_id: UUID,
    index: int,
    message: str,
    *,
    attempts: int,
    max_attempts: int,
    moment: datetime,
) -> bool:
    """Log a failed attempt. Returns True when the run is finished (no attempts are left)."""
    error = message[:MAX_ERROR_CHARACTERS]
    run = await db.get(AutomationRun, run_id)
    steps = [dict(step) for step in run.steps]
    step = steps[index]
    exhausted = attempts >= max_attempts
    steps[index] = {
        **step,
        "status": AutomationStepStatusEnum.FAILED if exhausted else step["status"],
        "attempts": step["attempts"] + 1,
        "error": error,
        "at": moment.isoformat(),
    }
    run.steps = steps
    run.attempts = attempts
    run.last_error = error
    if exhausted:
        run.status = AutomationRunStatusEnum.FAILED
        run.completed_at = moment
    else:
        run.status = AutomationRunStatusEnum.RETRYING
    await db.commit()
    return exhausted


async def _skip_run(db: AsyncSession, run_id: UUID, reason: str, moment: datetime) -> None:
    run = await db.get(AutomationRun, run_id)
    run.status = AutomationRunStatusEnum.SKIPPED
    run.reason = reason[:MAX_REASON_CHARACTERS]
    run.completed_at = moment
    await db.commit()


async def run_automation(db: AsyncSession, job: BackgroundJob) -> None:
    """Job handler: execute one run. Steps that already finished are not repeated."""
    # Imported here: the executors import the messaging stack, which imports this package's call lifecycle.
    from app.services.automations.actions import execute_step

    run_id = UUID(job.payload["run_id"])
    job_tenant = job.tenant_id
    attempts = job.attempts
    max_attempts = job.max_attempts
    moment = utc_now()

    run = await db.get(AutomationRun, run_id)
    if run is None or run.tenant_id != job_tenant or run.status in AutomationRunStatusEnum.TERMINAL:
        return
    rule = await db.get(Automation, run.automation_id) if run.automation_id is not None else None
    if rule is None:
        await _skip_run(db, run_id, RULE_DELETED, moment)
        return
    if not rule.is_active:
        await _skip_run(db, run_id, RULE_DISABLED, moment)
        return

    run.status = AutomationRunStatusEnum.RUNNING
    run.attempts = attempts
    contact = await _load_contact(db, job_tenant, run.contact_id)
    owner_raw = (run.context or {}).get("owner_id")
    ctx = StepContext(
        tenant_id=job_tenant,
        run=run,
        contact=contact,
        owner_id=UUID(owner_raw) if owner_raw else None,
        merge={**(run.context or {}), "contact": contact_snapshot(contact) if contact is not None else None},
        moment=moment,
    )
    # Read everything the loop needs now: a rollback expires the ORM objects.
    actions = list(run.actions or [])
    done_before = [step["status"] in ACTION_STEP_DONE for step in run.steps]
    await db.commit()

    for index, action in enumerate(actions):
        if index < len(done_before) and done_before[index]:
            continue
        try:
            outcome = await execute_step(db, ctx, action)
        except RetryableStepError as exc:
            # Keep the work the attempt staged (a failed message row, say), then log the failure.
            await db.commit()
            finished = await _record_failure(
                db, run_id, index, str(exc), attempts=attempts, max_attempts=max_attempts, moment=moment
            )
            if finished:
                return
            raise
        except Exception as exc:  # noqa: BLE001 - every failure is logged, then retried or failed
            await db.rollback()
            message = f"{type(exc).__name__}: {exc}"
            logger.warning("Automation run %s step %s failed on attempt %s: %s", run_id, index, attempts, message)
            finished = await _record_failure(
                db, run_id, index, message, attempts=attempts, max_attempts=max_attempts, moment=moment
            )
            if finished:
                return
            raise
        await _record_success(db, run_id, index, outcome.status, outcome.detail, moment)

    run = await db.get(AutomationRun, run_id)
    run.status = AutomationRunStatusEnum.SUCCEEDED
    run.completed_at = utc_now()
    run.last_error = None
    await db.commit()


async def requeue_run(db: AsyncSession, run: AutomationRun) -> None:
    """Queue a failed run again. Steps that succeeded stay done; the failed step and those after it run again."""
    steps = []
    for step in run.steps:
        if step["status"] == AutomationStepStatusEnum.FAILED:
            steps.append({**step, "status": AutomationStepStatusEnum.PENDING})
        else:
            steps.append(dict(step))
    run.steps = steps
    run.status = AutomationRunStatusEnum.QUEUED
    run.attempts = 0
    run.last_error = None
    run.completed_at = None
    run.manual_retries = (run.manual_retries or 0) + 1
    stage_run_job(db, run, attempt_key=run.manual_retries)


register_job(RUN_JOB_KIND, run_automation)
