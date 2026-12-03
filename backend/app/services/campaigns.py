"""Campaigns: one message to a segment, sent through durable jobs with idempotent keys.

Scheduling snapshots the audience into recipient rows and queues one job per recipient at the
scheduled time. Each job checks the policy again at send time, so consent withdrawn after
scheduling is honoured. Pausing leaves recipients pending. Resuming bumps the dispatch epoch and
queues the pending recipients again under new keys, so a stale job can never send twice.
A provider refusal is recorded on the recipient as failed and is not retried automatically.
"""

import logging
from datetime import date, datetime, time, timedelta
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    Campaign,
    CampaignRecipient,
    CampaignRecipientStatusEnum,
    CampaignStatusEnum,
    Contact,
    MessageStatusEnum,
)
from app.services.clock import utc_now
from app.models.models import BackgroundJob
from app.services.jobs import enqueue_job, register_job
from app.services.messaging import MessageBlockedError, send_message

logger = logging.getLogger(__name__)

SEND_RECIPIENT_KIND = "campaign.send_recipient"
MAX_AUDIENCE = 5000
EDITABLE_STATUSES = (CampaignStatusEnum.DRAFT,)
PENDING_CONTROL = (CampaignStatusEnum.SCHEDULED, CampaignStatusEnum.RUNNING, CampaignStatusEnum.PAUSED)


class CampaignStateError(Exception):
    """The requested change does not apply to the campaign's current status."""


class AudienceTooLargeError(Exception):
    """The segment matches more contacts than one campaign may reach."""


class EmptyAudienceError(Exception):
    """The segment matches no contacts, so there is nothing to send."""


def audience_query(tenant_id: UUID, segment: dict):
    """Active contacts in the tenant that match the segment. An empty segment matches every active contact."""
    conditions = [Contact.tenant_id == tenant_id, Contact.is_active.is_(True)]
    tag = segment.get("tag")
    if tag:
        conditions.append(Contact.tags.any(tag))
    lead_status = segment.get("lead_status")
    if lead_status:
        conditions.append(Contact.lead_status == lead_status)
    return select(Contact).where(*conditions).order_by(Contact.created_at, Contact.id)


async def audience(db: AsyncSession, tenant_id: UUID, segment: dict) -> list[Contact]:
    return list((await db.execute(audience_query(tenant_id, segment))).scalars().all())


async def calendar_campaigns(db: AsyncSession, tenant_id: UUID, start: date, end: date) -> list[Campaign]:
    """Campaigns whose scheduled send falls on a day from start to end, both inclusive, in time order.

    Drafts have no send time yet, so they are not on the calendar.
    """
    window_start = datetime.combine(start, time.min)
    window_end = datetime.combine(end + timedelta(days=1), time.min)
    result = await db.execute(
        select(Campaign)
        .where(
            Campaign.tenant_id == tenant_id,
            Campaign.scheduled_at.is_not(None),
            Campaign.scheduled_at >= window_start,
            Campaign.scheduled_at < window_end,
        )
        .order_by(Campaign.scheduled_at, Campaign.id)
    )
    return list(result.scalars().all())


async def _count_recipients(db: AsyncSession, campaign_id: UUID, status: str | None = None) -> int:
    query = select(func.count(CampaignRecipient.id)).where(CampaignRecipient.campaign_id == campaign_id)
    if status is not None:
        query = query.where(CampaignRecipient.status == status)
    return int((await db.execute(query)).scalar() or 0)


async def recipient_counts(db: AsyncSession, campaign_id: UUID) -> dict[str, int]:
    rows = await db.execute(
        select(CampaignRecipient.status, func.count(CampaignRecipient.id))
        .where(CampaignRecipient.campaign_id == campaign_id)
        .group_by(CampaignRecipient.status)
    )
    counts = {status: 0 for status in (
        CampaignRecipientStatusEnum.PENDING,
        CampaignRecipientStatusEnum.SENT,
        CampaignRecipientStatusEnum.FAILED,
        CampaignRecipientStatusEnum.SKIPPED,
    )}
    for status, count in rows.all():
        counts[status] = int(count)
    return counts


async def _queue_pending(db: AsyncSession, campaign: Campaign, run_after) -> int:
    """Queue one job per pending recipient for the campaign's current dispatch epoch."""
    pending = (
        await db.execute(
            select(CampaignRecipient.id).where(
                CampaignRecipient.campaign_id == campaign.id,
                CampaignRecipient.status == CampaignRecipientStatusEnum.PENDING,
            )
        )
    ).scalars().all()
    for recipient_id in pending:
        await enqueue_job(
            db,
            tenant_id=campaign.tenant_id,
            kind=SEND_RECIPIENT_KIND,
            payload={
                "campaign_id": str(campaign.id),
                "recipient_id": str(recipient_id),
                "epoch": campaign.dispatch_epoch,
            },
            idempotency_key=f"campaign:{campaign.id}:{campaign.dispatch_epoch}:{recipient_id}",
            run_after=run_after,
        )
    return len(pending)


async def schedule(db: AsyncSession, campaign: Campaign, scheduled_at, moment=None) -> int:
    """Snapshot the audience and queue the sends. Returns the number of recipients queued."""
    if campaign.status not in EDITABLE_STATUSES:
        raise CampaignStateError("Only a draft campaign can be scheduled")
    contacts = await audience(db, campaign.tenant_id, campaign.segment or {})
    if not contacts:
        raise EmptyAudienceError("No contacts match this segment")
    if len(contacts) > MAX_AUDIENCE:
        raise AudienceTooLargeError(f"This segment matches more than {MAX_AUDIENCE} contacts")
    for contact in contacts:
        db.add(
            CampaignRecipient(
                tenant_id=campaign.tenant_id,
                campaign_id=campaign.id,
                contact_id=contact.id,
                status=CampaignRecipientStatusEnum.PENDING,
            )
        )
    campaign.status = CampaignStatusEnum.SCHEDULED
    campaign.scheduled_at = scheduled_at or moment or utc_now()
    campaign.dispatch_epoch += 1
    await db.flush()
    return await _queue_pending(db, campaign, campaign.scheduled_at)


async def pause(db: AsyncSession, campaign: Campaign) -> None:
    if campaign.status not in (CampaignStatusEnum.SCHEDULED, CampaignStatusEnum.RUNNING):
        raise CampaignStateError("Only a scheduled or running campaign can be paused")
    campaign.status = CampaignStatusEnum.PAUSED


async def resume(db: AsyncSession, campaign: Campaign, moment=None) -> int:
    if campaign.status != CampaignStatusEnum.PAUSED:
        raise CampaignStateError("Only a paused campaign can be resumed")
    campaign.status = CampaignStatusEnum.SCHEDULED
    campaign.dispatch_epoch += 1
    await db.flush()
    return await _queue_pending(db, campaign, moment or utc_now())


async def cancel(db: AsyncSession, campaign: Campaign) -> None:
    if campaign.status not in (CampaignStatusEnum.DRAFT, *PENDING_CONTROL):
        raise CampaignStateError("This campaign has already finished")
    if campaign.status != CampaignStatusEnum.DRAFT:
        await db.execute(
            update(CampaignRecipient)
            .where(
                CampaignRecipient.campaign_id == campaign.id,
                CampaignRecipient.status == CampaignRecipientStatusEnum.PENDING,
            )
            .values(status=CampaignRecipientStatusEnum.SKIPPED, reason="The campaign was cancelled")
        )
    campaign.status = CampaignStatusEnum.CANCELLED
    campaign.completed_at = utc_now()


async def _finish_if_done(db: AsyncSession, campaign: Campaign, moment) -> None:
    if campaign.status != CampaignStatusEnum.RUNNING:
        return
    if await _count_recipients(db, campaign.id, CampaignRecipientStatusEnum.PENDING) == 0:
        campaign.status = CampaignStatusEnum.COMPLETED
        campaign.completed_at = moment


def _skip(recipient: CampaignRecipient, reason: str) -> None:
    recipient.status = CampaignRecipientStatusEnum.SKIPPED
    recipient.reason = reason[:255]


async def handle_send_recipient(db: AsyncSession, job: BackgroundJob) -> None:
    """Send one campaign message. Runs inside the job's transaction, which commits with the outcome."""
    payload = job.payload
    recipient = await db.get(CampaignRecipient, UUID(payload["recipient_id"]))
    if recipient is None or recipient.tenant_id != job.tenant_id:
        return
    if recipient.status != CampaignRecipientStatusEnum.PENDING:
        return
    campaign = await db.get(Campaign, recipient.campaign_id)
    if campaign is None or campaign.dispatch_epoch != payload["epoch"]:
        # A newer dispatch of this campaign owns the recipient now.
        return
    if campaign.status == CampaignStatusEnum.PAUSED:
        return
    moment = utc_now()
    if campaign.status == CampaignStatusEnum.CANCELLED:
        _skip(recipient, "The campaign was cancelled")
        return
    if campaign.status not in (CampaignStatusEnum.SCHEDULED, CampaignStatusEnum.RUNNING):
        return
    if campaign.status == CampaignStatusEnum.SCHEDULED:
        campaign.status = CampaignStatusEnum.RUNNING
        campaign.started_at = moment
    contact = await db.get(Contact, recipient.contact_id)
    if contact is None or contact.tenant_id != campaign.tenant_id:
        _skip(recipient, "The contact no longer exists")
        await _finish_if_done(db, campaign, moment)
        return
    try:
        message = await send_message(
            db,
            tenant_id=campaign.tenant_id,
            contact=contact,
            channel=campaign.channel,
            body=campaign.body,
            subject=campaign.subject,
            moment=moment,
            campaign_id=campaign.id,
        )
    except MessageBlockedError as exc:
        _skip(recipient, str(exc))
    else:
        recipient.message_id = message.id
        if message.status == MessageStatusEnum.FAILED:
            recipient.status = CampaignRecipientStatusEnum.FAILED
            recipient.reason = (message.error or "The message could not be sent")[:255]
        else:
            recipient.status = CampaignRecipientStatusEnum.SENT
    await _finish_if_done(db, campaign, moment)


register_job(SEND_RECIPIENT_KIND, handle_send_recipient)
