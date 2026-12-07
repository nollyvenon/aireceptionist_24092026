"""Usage metering for a workspace's current billing period.

Every figure is measured from the table that records the activity, so nothing is cached and nothing
drifts. The period is the subscription's billing cycle while that cycle covers now, and the calendar
month (UTC) otherwise, which is also how a workspace with no subscription is measured.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    Call,
    KnowledgeBaseDoc,
    Message,
    MessageChannelEnum,
    MessageDirectionEnum,
    Subscription,
    User,
)
from app.services import one_time_tokens as tokens

BYTES_PER_GB = 1024**3


@dataclass(frozen=True)
class BillingPeriod:
    start: datetime
    end: datetime

    def contains(self, moment: datetime) -> bool:
        return self.start <= moment < self.end


@dataclass(frozen=True)
class UsageSnapshot:
    period: BillingPeriod
    calls: int
    seconds: int
    seats_used: int
    sms_sent: int
    storage_bytes: int

    @property
    def minutes(self) -> float:
        return round(self.seconds / 60, 2)

    @property
    def storage_gb(self) -> float:
        return round(self.storage_bytes / BYTES_PER_GB, 4)


def calendar_month(now: datetime) -> BillingPeriod:
    """The UTC calendar month that contains now."""
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if start.month == 12:
        end = start.replace(year=start.year + 1, month=1)
    else:
        end = start.replace(month=start.month + 1)
    return BillingPeriod(start=start, end=end)


async def latest_subscription(db: AsyncSession, tenant_id: UUID) -> Subscription | None:
    """The most recent subscription record for a workspace, or None when it has never had one."""
    return (
        await db.execute(
            select(Subscription)
            .where(Subscription.tenant_id == tenant_id)
            .order_by(desc(Subscription.created_at))
            .limit(1)
        )
    ).scalar_one_or_none()


async def billing_period(
    db: AsyncSession, tenant_id: UUID, now: datetime
) -> BillingPeriod:
    """The subscription's cycle while it covers now, otherwise the calendar month."""
    subscription = await latest_subscription(db, tenant_id)
    if subscription is not None:
        start = cast("datetime | None", subscription.billing_cycle_start)
        end = cast("datetime | None", subscription.billing_cycle_end)
        if start is not None and end is not None:
            cycle = BillingPeriod(start=start, end=end)
            if cycle.contains(now):
                return cycle
    return calendar_month(now)


async def call_usage(
    db: AsyncSession, tenant_id: UUID, period: BillingPeriod
) -> tuple[int, int]:
    """Calls started in the period and the seconds they lasted."""
    row = (
        await db.execute(
            select(
                func.count(Call.id), func.coalesce(func.sum(Call.duration_seconds), 0)
            ).where(
                Call.tenant_id == tenant_id,
                Call.started_at >= period.start,
                Call.started_at < period.end,
            )
        )
    ).one()
    return int(row[0] or 0), int(row[1] or 0)


async def seats_used(db: AsyncSession, tenant_id: UUID, now: datetime) -> int:
    """Active members plus invitations that are still open. An open invitation holds its seat."""
    members = await db.scalar(
        select(func.count(User.id)).where(
            User.tenant_id == tenant_id, User.is_active.is_(True)
        )
    )
    open_invitations = await db.scalar(
        select(func.count(tokens.OneTimeToken.id)).where(
            tokens.OneTimeToken.tenant_id == tenant_id,
            tokens.OneTimeToken.purpose == tokens.PURPOSE_INVITATION,
            tokens.OneTimeToken.used_at.is_(None),
            tokens.OneTimeToken.expires_at > now,
        )
    )
    return int(members or 0) + int(open_invitations or 0)


async def sms_sent(db: AsyncSession, tenant_id: UUID, period: BillingPeriod) -> int:
    count = await db.scalar(
        select(func.count(Message.id)).where(
            Message.tenant_id == tenant_id,
            Message.channel == MessageChannelEnum.SMS,
            Message.direction == MessageDirectionEnum.OUTBOUND,
            Message.created_at >= period.start,
            Message.created_at < period.end,
        )
    )
    return int(count or 0)


async def storage_bytes(db: AsyncSession, tenant_id: UUID) -> int:
    """Bytes held by the workspace's knowledge base documents. The current total, not a period figure."""
    total = await db.scalar(
        select(
            func.coalesce(func.sum(func.octet_length(KnowledgeBaseDoc.content)), 0)
        ).where(KnowledgeBaseDoc.tenant_id == tenant_id)
    )
    return int(total or 0)


async def measure(db: AsyncSession, tenant_id: UUID, now: datetime) -> UsageSnapshot:
    period = await billing_period(db, tenant_id, now)
    calls, seconds = await call_usage(db, tenant_id, period)
    return UsageSnapshot(
        period=period,
        calls=calls,
        seconds=seconds,
        seats_used=await seats_used(db, tenant_id, now),
        sms_sent=await sms_sent(db, tenant_id, period),
        storage_bytes=await storage_bytes(db, tenant_id),
    )
