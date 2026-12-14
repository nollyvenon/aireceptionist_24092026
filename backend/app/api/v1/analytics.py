from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from datetime import datetime, timedelta, timezone
from uuid import UUID

from app.database import get_db
from app.models.models import Call, Appointment, Contact, User
from app.security.security import get_current_user, get_current_tenant_id

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/overview")
async def get_overview(
    days: int = Query(30, ge=1, le=365),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get analytics overview"""
    start_date = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)

    # Total calls
    calls_result = await db.execute(
        select(func.count(Call.id)).where(
            Call.tenant_id == tenant_id,
            Call.started_at >= start_date
        )
    )
    total_calls = calls_result.scalar() or 0

    # Answered calls
    answered_result = await db.execute(
        select(func.count(Call.id)).where(
            Call.tenant_id == tenant_id,
            Call.status == "completed",
            Call.started_at >= start_date
        )
    )
    answered_calls = answered_result.scalar() or 0

    # Missed calls
    missed_result = await db.execute(
        select(func.count(Call.id)).where(
            Call.tenant_id == tenant_id,
            Call.status == "missed",
            Call.started_at >= start_date
        )
    )
    missed_calls = missed_result.scalar() or 0

    # Appointments booked
    appts_result = await db.execute(
        select(func.count(Appointment.id)).where(
            Appointment.tenant_id == tenant_id,
            Appointment.created_at >= start_date
        )
    )
    appointments_booked = appts_result.scalar() or 0

    # Qualified leads
    qualified_result = await db.execute(
        select(func.count(Contact.id)).where(
            Contact.tenant_id == tenant_id,
            Contact.lead_status == "qualified",
            Contact.created_at >= start_date
        )
    )
    qualified_leads = qualified_result.scalar() or 0

    conversion_rate = (appointments_booked / total_calls * 100) if total_calls > 0 else 0

    return {
        "total_calls": total_calls,
        "answered_calls": answered_calls,
        "missed_calls": missed_calls,
        "answer_rate": (answered_calls / total_calls * 100) if total_calls > 0 else 0,
        "appointments_booked": appointments_booked,
        "qualified_leads": qualified_leads,
        "conversion_rate": conversion_rate,
        "period_days": days,
    }


@router.get("/calls")
async def get_calls_analytics(
    days: int = Query(7, ge=1, le=365),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get calls analytics by day"""
    start_date = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)

    result = await db.execute(
        select(Call).where(
            Call.tenant_id == tenant_id,
            Call.started_at >= start_date
        )
    )
    calls = result.scalars().all()

    # Group by date
    by_date = {}
    for call in calls:
        if call.started_at:
            date_key = call.started_at.date().isoformat()
            if date_key not in by_date:
                by_date[date_key] = {
                    "total": 0,
                    "answered": 0,
                    "missed": 0,
                    "average_duration": 0,
                }
            by_date[date_key]["total"] += 1
            if call.status == "completed":
                by_date[date_key]["answered"] += 1
            elif call.status == "missed":
                by_date[date_key]["missed"] += 1

    return {
        "by_date": by_date,
        "period_days": days,
    }


SENTIMENT_LABELS = ("positive", "neutral", "negative")


@router.get("/sentiment")
async def get_sentiment_analytics(
    days: int = Query(30, ge=1, le=365),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Call sentiment breakdown for the period. Calls with no recognised score (empty or unknown label) are counted as unscored."""
    start_date = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)

    result = await db.execute(
        select(Call.sentiment, func.count(Call.id))
        .where(Call.tenant_id == tenant_id, Call.started_at >= start_date)
        .group_by(Call.sentiment)
    )
    counts = {label: 0 for label in SENTIMENT_LABELS}
    counts["unscored"] = 0
    for sentiment, count in result.all():
        normalized = (sentiment or "").strip().lower()
        if not normalized:
            counts["unscored"] += count
        elif normalized in SENTIMENT_LABELS:
            counts[normalized] += count
        else:
            counts["unscored"] += count

    total = sum(counts.values())
    scored = total - counts["unscored"]
    return {
        "period_days": days,
        "total_calls": total,
        "counts": counts,
        "positive_share": (counts["positive"] / scored * 100) if scored else 0,
    }
