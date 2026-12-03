"""Campaigns: draft, preview the audience, schedule, pause, resume and cancel one-off messages."""

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import Campaign, CampaignStatusEnum, User
from app.schemas.messaging import (
    CampaignAudienceResponse,
    CampaignCreate,
    CampaignListResponse,
    CampaignResponse,
    CampaignScheduleRequest,
    MAX_SMS_CHARACTERS,
    CampaignUpdate,
)
from app.security.audit import record_audit
from app.security.feature_gate import require_messaging_module
from app.security.permissions import WRITE_ROLES
from app.security.security import get_current_tenant_id, get_current_user, require_role
from app.services import campaigns as service
from app.services.clock import utc_now
from app.services.messaging_policy import send_block_reason

router = APIRouter(
    prefix="/campaigns",
    tags=["Campaigns"],
    dependencies=[Depends(require_messaging_module)],
)


async def _load(db: AsyncSession, tenant_id: UUID, campaign_id: UUID) -> Campaign:
    result = await db.execute(select(Campaign).where(Campaign.id == campaign_id, Campaign.tenant_id == tenant_id))
    campaign = result.scalar_one_or_none()
    if campaign is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")
    return campaign


async def _to_response(db: AsyncSession, campaign: Campaign) -> CampaignResponse:
    return CampaignResponse(
        id=campaign.id,
        name=campaign.name,
        channel=campaign.channel,
        subject=campaign.subject,
        body=campaign.body,
        segment=campaign.segment or {},
        status=campaign.status,
        scheduled_at=campaign.scheduled_at,
        started_at=campaign.started_at,
        completed_at=campaign.completed_at,
        recipients=await service.recipient_counts(db, campaign.id),
        created_at=campaign.created_at,
    )


async def _audit(db, request, tenant_id, user_id, campaign: Campaign, action: str, changes: dict) -> None:
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=user_id,
        action=action,
        resource_type="campaign",
        resource_id=str(campaign.id),
        changes=changes,
    )


def _conflict(exc: Exception) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))


@router.get("", response_model=CampaignListResponse)
async def list_campaigns(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status_filter: str | None = Query(None, alias="status"),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    filters = [Campaign.tenant_id == tenant_id]
    if status_filter is not None:
        if status_filter not in CampaignStatusEnum.ALL:
            raise HTTPException(status_code=422, detail="Unknown campaign status")
        filters.append(Campaign.status == status_filter)
    total = (await db.execute(select(func.count(Campaign.id)).where(*filters))).scalar() or 0
    rows = (
        await db.execute(
            select(Campaign)
            .where(*filters)
            .order_by(Campaign.created_at.desc(), Campaign.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    items = [await _to_response(db, campaign) for campaign in rows]
    return CampaignListResponse(total=int(total), page=page, page_size=page_size, items=items)


@router.post("", response_model=CampaignResponse, status_code=status.HTTP_201_CREATED)
async def create_campaign(
    request: Request,
    data: CampaignCreate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    campaign = Campaign(
        tenant_id=tenant_id,
        created_by=current_user.id,
        name=data.name.strip(),
        channel=data.channel,
        subject=data.subject.strip() if data.subject else None,
        body=data.body,
        segment=data.segment.model_dump(exclude_none=True),
        status=CampaignStatusEnum.DRAFT,
    )
    db.add(campaign)
    await db.flush()
    await _audit(db, request, tenant_id, current_user.id, campaign, "campaign.create", {"channel": data.channel})
    await db.commit()
    return await _to_response(db, campaign)


@router.get("/{campaign_id}", response_model=CampaignResponse)
async def get_campaign(
    campaign_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    return await _to_response(db, await _load(db, tenant_id, campaign_id))


@router.patch("/{campaign_id}", response_model=CampaignResponse)
async def update_campaign(
    campaign_id: UUID,
    request: Request,
    data: CampaignUpdate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    campaign = await _load(db, tenant_id, campaign_id)
    if campaign.status != CampaignStatusEnum.DRAFT:
        raise _conflict(service.CampaignStateError("Only a draft campaign can be edited"))
    sent = data.model_fields_set
    if "name" in sent and data.name is not None:
        campaign.name = data.name.strip()
    if "channel" in sent and data.channel is not None:
        campaign.channel = data.channel
    if "subject" in sent:
        campaign.subject = data.subject.strip() if data.subject else None
    if "body" in sent and data.body is not None:
        campaign.body = data.body
    if "segment" in sent and data.segment is not None:
        campaign.segment = data.segment.model_dump(exclude_none=True)
    if campaign.channel == "email" and not campaign.subject:
        raise HTTPException(status_code=422, detail="An email campaign needs a subject")
    if campaign.channel != "email" and len(campaign.body) > MAX_SMS_CHARACTERS:
        raise HTTPException(status_code=422, detail=f"A text campaign body is limited to {MAX_SMS_CHARACTERS} characters")
    await _audit(db, request, tenant_id, current_user.id, campaign, "campaign.update", {"fields": sorted(sent)})
    await db.commit()
    return await _to_response(db, campaign)


@router.get("/{campaign_id}/audience", response_model=CampaignAudienceResponse)
async def preview_audience(
    campaign_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """How many contacts the segment matches now, and why the others would be skipped. Nothing is sent."""
    campaign = await _load(db, tenant_id, campaign_id)
    contacts = await service.audience(db, tenant_id, campaign.segment or {})
    moment = utc_now()
    blocked: dict[str, int] = {}
    eligible = 0
    for contact in contacts:
        reason = await send_block_reason(
            db, tenant_id=tenant_id, contact=contact, channel=campaign.channel, moment=moment
        )
        if reason is None:
            eligible += 1
        else:
            blocked[reason] = blocked.get(reason, 0) + 1
    return CampaignAudienceResponse(matched=len(contacts), eligible=eligible, blocked=blocked)


@router.post("/{campaign_id}/schedule", response_model=CampaignResponse)
async def schedule_campaign(
    campaign_id: UUID,
    request: Request,
    data: CampaignScheduleRequest | None = None,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    campaign = await _load(db, tenant_id, campaign_id)
    when: datetime | None = data.scheduled_at if data else None
    if when is not None and when.tzinfo is not None:
        when = when.astimezone(timezone.utc).replace(tzinfo=None)
    try:
        queued = await service.schedule(db, campaign, when, utc_now())
    except service.CampaignStateError as exc:
        raise _conflict(exc) from exc
    except (service.EmptyAudienceError, service.AudienceTooLargeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await _audit(db, request, tenant_id, current_user.id, campaign, "campaign.schedule", {"recipients": queued})
    await db.commit()
    return await _to_response(db, campaign)


@router.post("/{campaign_id}/pause", response_model=CampaignResponse)
async def pause_campaign(
    campaign_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    campaign = await _load(db, tenant_id, campaign_id)
    try:
        await service.pause(db, campaign)
    except service.CampaignStateError as exc:
        raise _conflict(exc) from exc
    await _audit(db, request, tenant_id, current_user.id, campaign, "campaign.pause", {})
    await db.commit()
    return await _to_response(db, campaign)


@router.post("/{campaign_id}/resume", response_model=CampaignResponse)
async def resume_campaign(
    campaign_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    campaign = await _load(db, tenant_id, campaign_id)
    try:
        queued = await service.resume(db, campaign, utc_now())
    except service.CampaignStateError as exc:
        raise _conflict(exc) from exc
    await _audit(db, request, tenant_id, current_user.id, campaign, "campaign.resume", {"recipients": queued})
    await db.commit()
    return await _to_response(db, campaign)


@router.post("/{campaign_id}/cancel", response_model=CampaignResponse)
async def cancel_campaign(
    campaign_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    campaign = await _load(db, tenant_id, campaign_id)
    try:
        await service.cancel(db, campaign)
    except service.CampaignStateError as exc:
        raise _conflict(exc) from exc
    await _audit(db, request, tenant_id, current_user.id, campaign, "campaign.cancel", {})
    await db.commit()
    return await _to_response(db, campaign)
