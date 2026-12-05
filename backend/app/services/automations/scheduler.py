"""Scheduled rules: when they fire, and which contacts a firing reaches.

The worker calls fire_due_schedules on a short tick. It claims due rules with row locks, so two
workers never claim the same rule, and it stages one fire job per slot in the same commit that
advances the rule to its next slot. The fire job pages through the rule's segment by contact id and
creates one run per matching contact. Each run's dedupe key includes the slot, so a retried fire job
creates nothing twice. A scheduled rule records only the contacts it acts on.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.models import Automation, AutomationRun, BackgroundJob, Contact, Tenant
from app.services.automations import catalog
from app.services.automations.conditions import conditions_match
from app.services.automations.engine import AUTOMATION_MAX_ATTEMPTS, contact_snapshot, new_run, stage_run_job
from app.services.campaigns import audience_query
from app.services.clock import utc_now
from app.services.jobs import register_job, stage_job

FIRE_JOB_KIND = "automation.fire_schedule"
FIRE_PAGE_SIZE = 200
DUE_RULES_PER_TICK = 100
SCHEDULE_CHECK_EVERY = timedelta(seconds=60)


def _zone(name: str | None) -> ZoneInfo | timezone:
    if not name:
        return timezone.utc
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return timezone.utc


def next_fire_after(config: dict[str, Any], moment: datetime, tz_name: str | None) -> datetime:
    """The first slot strictly after `moment`. Both the input and the result are naive UTC.

    An hourly rule fires at the top of each hour, UTC. A daily rule fires at its time on the tenant's
    local clock, so the slot moves with daylight saving changes and stays at the same local time.
    """
    if config["frequency"] == "hourly":
        return moment.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    hour, minute = (int(part) for part in config["time"].split(":"))
    local_now = moment.replace(tzinfo=timezone.utc).astimezone(_zone(tz_name))
    candidate = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= local_now:
        candidate = (local_now + timedelta(days=1)).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return candidate.astimezone(timezone.utc).replace(tzinfo=None)


async def first_slot(db: AsyncSession, tenant_id: UUID, config: dict[str, Any], moment: datetime) -> datetime:
    """The first slot a newly saved or re-enabled scheduled rule fires at."""
    tenant = await db.get(Tenant, tenant_id)
    return next_fire_after(config, moment, tenant.timezone if tenant else None)


def _dedupe_key(automation_id: UUID, slot: str, contact_id: UUID) -> str:
    return f"schedule:{automation_id}:{slot}:{contact_id}"


async def fire_due_schedules(db: AsyncSession, now: datetime) -> int:
    """Claim the scheduled rules that are due, stage a fire job for each slot and advance them.

    Returns the number of slots claimed. Does nothing when the automation module is off.
    """
    if not settings.AUTOMATIONS_MODULE_ENABLED:
        return 0
    result = await db.execute(
        select(Automation)
        .where(
            Automation.trigger == catalog.SCHEDULE_RECURRING,
            Automation.is_active.is_(True),
            Automation.next_run_at.is_not(None),
            Automation.next_run_at <= now,
        )
        .order_by(Automation.next_run_at, Automation.id)
        .limit(DUE_RULES_PER_TICK)
        .with_for_update(skip_locked=True)
    )
    rules = list(result.scalars().all())
    for rule in rules:
        slot = rule.next_run_at
        tenant = await db.get(Tenant, rule.tenant_id)
        rule.next_run_at = next_fire_after(rule.trigger_config or {}, now, tenant.timezone if tenant else None)
        stage_job(
            db,
            tenant_id=rule.tenant_id,
            kind=FIRE_JOB_KIND,
            payload={"automation_id": str(rule.id), "slot": slot.isoformat()},
            idempotency_key=f"automation-fire:{rule.id}:{slot.isoformat()}",
            max_attempts=AUTOMATION_MAX_ATTEMPTS,
        )
    await db.commit()
    return len(rules)


async def fire_schedule(db: AsyncSession, job: BackgroundJob) -> None:
    """Job handler: create one run for each contact in the rule's segment that the rule's conditions hold for."""
    rule = await db.get(Automation, UUID(job.payload["automation_id"]))
    if rule is None or rule.tenant_id != job.tenant_id:
        return
    if not rule.is_active or rule.trigger != catalog.SCHEDULE_RECURRING:
        return
    slot: str = job.payload["slot"]
    segment = (rule.trigger_config or {}).get("segment") or {}
    tenant_id = rule.tenant_id
    rule_id = rule.id
    rule_conditions = list(rule.conditions or [])
    last_id: UUID | None = None
    while True:
        query = audience_query(tenant_id, segment).order_by(None).order_by(Contact.id).limit(FIRE_PAGE_SIZE)
        if last_id is not None:
            query = query.where(Contact.id > last_id)
        page = list((await db.execute(query)).scalars().all())
        if not page:
            break
        keys = {_dedupe_key(rule_id, slot, contact.id): contact for contact in page}
        existing = set(
            (await db.execute(select(AutomationRun.dedupe_key).where(AutomationRun.dedupe_key.in_(keys)))).scalars().all()
        )
        moment = utc_now()
        for key, contact in keys.items():
            if key in existing:
                continue
            snapshot = {"contact": contact_snapshot(contact)}
            if not conditions_match(rule_conditions, snapshot):
                continue
            run = new_run(
                tenant_id=tenant_id,
                rule=rule,
                dedupe_key=key,
                subject_type="contact",
                subject_id=contact.id,
                contact_id=contact.id,
                context=snapshot,
                matched=True,
                moment=moment,
            )
            db.add(run)
            stage_run_job(db, run)
            rule.executions = (rule.executions or 0) + 1
        rule.last_executed = moment
        await db.commit()
        last_id = page[-1].id
        if len(page) < FIRE_PAGE_SIZE:
            break


register_job(FIRE_JOB_KIND, fire_schedule)
