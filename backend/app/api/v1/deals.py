"""Deals: opportunities that move through a pipeline and close as won or lost."""


from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import Company, Contact, Deal, DealStatusEnum, Pipeline, User
from app.schemas.crm import (
    DealCreate,
    DealLost,
    DealListResponse,
    DealResponse,
    DealStageMove,
    DealUpdate,
    ForecastResponse,
)
from app.security.feature_gate import require_crm_module
from app.security.permissions import DELETE_ROLES, WRITE_ROLES
from app.security.references import ensure_reference
from app.security.security import get_current_tenant_id, get_current_user, require_role
from app.services.activity_log import stage_activity
from app.services.automations.catalog import DEAL_STAGE_CHANGED
from app.services.automations.engine import deal_snapshot, emit_event
from app.services.clock import utc_now
from app.services.forecast import distinct_currencies, stage_probability, summarize

router = APIRouter(prefix="/deals", tags=["Deals"], dependencies=[Depends(require_crm_module)])

CURRENCY_QUERY = Query(None, min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deal not found")


async def _load(db: AsyncSession, deal_id: UUID, tenant_id: UUID) -> Deal:
    result = await db.execute(select(Deal).where(Deal.id == deal_id, Deal.tenant_id == tenant_id))
    deal = result.scalar_one_or_none()
    if deal is None:
        raise _not_found()
    return deal


async def _load_pipeline(db: AsyncSession, pipeline_id: UUID, tenant_id: UUID) -> Pipeline:
    result = await db.execute(select(Pipeline).where(Pipeline.id == pipeline_id, Pipeline.tenant_id == tenant_id))
    pipeline = result.scalar_one_or_none()
    if pipeline is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pipeline not found")
    return pipeline


def _closed_check(deal: Deal) -> None:
    if deal.status != DealStatusEnum.OPEN:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"A {deal.status} deal cannot change stage")


@router.get("", response_model=DealListResponse)
async def list_deals(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    pipeline_id: UUID | None = Query(None),
    stage_key: str | None = Query(None, max_length=50),
    status_filter: str | None = Query(None, alias="status"),
    owner_id: UUID | None = Query(None),
    contact_id: UUID | None = Query(None),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """List deals, newest first, with optional filters."""
    filters = [Deal.tenant_id == tenant_id]
    if pipeline_id:
        filters.append(Deal.pipeline_id == pipeline_id)
    if stage_key:
        filters.append(Deal.stage_key == stage_key)
    if status_filter:
        if status_filter not in DealStatusEnum.ALL:
            raise HTTPException(status_code=422, detail="Unknown deal status")
        filters.append(Deal.status == status_filter)
    if owner_id:
        filters.append(Deal.owner_id == owner_id)
    if contact_id:
        filters.append(Deal.contact_id == contact_id)

    total = (await db.execute(select(func.count(Deal.id)).where(*filters))).scalar() or 0
    rows = await db.execute(
        select(Deal).where(*filters).order_by(Deal.created_at.desc(), Deal.id).offset((page - 1) * page_size).limit(page_size)
    )
    return DealListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=[DealResponse.model_validate(d) for d in rows.scalars().all()],
    )


@router.post("", response_model=DealResponse, status_code=status.HTTP_201_CREATED)
async def create_deal(
    data: DealCreate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Create a deal in a pipeline. Without a stage it starts in the pipeline's first stage."""
    pipeline = await _load_pipeline(db, data.pipeline_id, tenant_id)
    await ensure_reference(db, Contact, data.contact_id, tenant_id)
    await ensure_reference(db, Company, data.company_id, tenant_id)
    await ensure_reference(db, User, data.owner_id, tenant_id)

    if not pipeline.stages:
        raise HTTPException(status_code=422, detail="The pipeline has no stages")
    stage_key = data.stage_key or pipeline.stages[0]["key"]
    probability = stage_probability(pipeline.stages, stage_key)
    if probability is None:
        raise HTTPException(status_code=422, detail="Stage is not part of this pipeline")

    now = utc_now()
    deal = Deal(
        tenant_id=tenant_id,
        pipeline_id=pipeline.id,
        title=data.title.strip(),
        stage_key=stage_key,
        amount=data.amount,
        currency=data.currency,
        probability=probability,
        status=DealStatusEnum.OPEN,
        contact_id=data.contact_id,
        company_id=data.company_id,
        owner_id=data.owner_id,
        expected_close_date=data.expected_close_date,
        stage_history=[{"from": None, "to": stage_key, "probability": probability, "at": now.isoformat(), "by": str(current_user.id)}],
    )
    db.add(deal)
    await db.commit()
    await db.refresh(deal)
    return DealResponse.model_validate(deal)


@router.get("/forecast", response_model=ForecastResponse)
async def forecast(
    pipeline_id: UUID = Query(...),
    currency: str | None = CURRENCY_QUERY,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Forecast for one pipeline in one currency. The formulas are in app/services/forecast.py."""
    pipeline = await _load_pipeline(db, pipeline_id, tenant_id)
    deals = (
        await db.execute(select(Deal).where(Deal.tenant_id == tenant_id, Deal.pipeline_id == pipeline_id))
    ).scalars().all()

    currencies = distinct_currencies(deals)
    if currency is None:
        if len(currencies) > 1:
            raise HTTPException(
                status_code=422,
                detail=f"This pipeline has deals in several currencies ({', '.join(sorted(currencies))}). Pass ?currency=",
            )
        currency = next(iter(currencies), "USD")
    selected = [d for d in deals if d.currency == currency]
    result = summarize(pipeline.stages, selected)
    return ForecastResponse(pipeline_id=pipeline.id, currency=currency, **result)


@router.get("/{deal_id}", response_model=DealResponse)
async def get_deal(
    deal_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get one deal with its stage history."""
    return DealResponse.model_validate(await _load(db, deal_id, tenant_id))


@router.patch("/{deal_id}", response_model=DealResponse)
async def update_deal(
    deal_id: UUID,
    data: DealUpdate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Change the deal's details. Stage changes go through the stage action."""
    deal = await _load(db, deal_id, tenant_id)
    changes = data.model_dump(exclude_unset=True)
    await ensure_reference(db, Contact, changes.get("contact_id"), tenant_id)
    await ensure_reference(db, Company, changes.get("company_id"), tenant_id)
    await ensure_reference(db, User, changes.get("owner_id"), tenant_id)
    if "title" in changes and changes["title"] is not None:
        changes["title"] = changes["title"].strip()
    for field, value in changes.items():
        if value is None and field in ("title", "currency"):
            continue
        setattr(deal, field, value)
    await db.commit()
    await db.refresh(deal)
    return DealResponse.model_validate(deal)


@router.post("/{deal_id}/stage", response_model=DealResponse)
async def move_stage(
    deal_id: UUID,
    data: DealStageMove,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Move an open deal to another stage. The move is added to the stage history and the timeline."""
    deal = await _load(db, deal_id, tenant_id)
    _closed_check(deal)
    pipeline = await _load_pipeline(db, deal.pipeline_id, tenant_id)
    probability = stage_probability(pipeline.stages, data.stage_key)
    if probability is None:
        raise HTTPException(status_code=422, detail="Stage is not part of this pipeline")
    if data.stage_key == deal.stage_key:
        return DealResponse.model_validate(deal)

    previous = deal.stage_key
    deal.stage_history = [
        *(deal.stage_history or []),
        {
            "from": previous,
            "to": data.stage_key,
            "probability": probability,
            "at": utc_now().isoformat(),
            "by": str(current_user.id),
        },
    ]
    deal.stage_key = data.stage_key
    deal.probability = probability
    stage_activity(
        db,
        tenant_id=tenant_id,
        kind="system",
        subject=f"Deal moved from {previous} to {data.stage_key}",
        created_by=current_user.id,
        contact_id=deal.contact_id,
        company_id=deal.company_id,
        deal_id=deal.id,
    )
    await emit_event(
        db,
        tenant_id=tenant_id,
        trigger=DEAL_STAGE_CHANGED,
        subject_id=deal.id,
        snapshot={"deal": deal_snapshot(deal, from_stage=previous)},
        contact_id=deal.contact_id,
        owner_id=deal.owner_id,
        moment=utc_now(),
    )
    await db.commit()
    await db.refresh(deal)
    return DealResponse.model_validate(deal)


@router.post("/{deal_id}/won", response_model=DealResponse)
async def mark_won(
    deal_id: UUID,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Close an open deal as won. Its probability becomes 100."""
    deal = await _load(db, deal_id, tenant_id)
    _closed_check(deal)
    deal.status = DealStatusEnum.WON
    deal.probability = 100
    deal.closed_at = utc_now()
    stage_activity(
        db,
        tenant_id=tenant_id,
        kind="system",
        subject="Deal won",
        created_by=current_user.id,
        contact_id=deal.contact_id,
        company_id=deal.company_id,
        deal_id=deal.id,
    )
    await db.commit()
    await db.refresh(deal)
    return DealResponse.model_validate(deal)


@router.post("/{deal_id}/lost", response_model=DealResponse)
async def mark_lost(
    deal_id: UUID,
    data: DealLost,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Close an open deal as lost with a reason. Its probability becomes 0."""
    deal = await _load(db, deal_id, tenant_id)
    _closed_check(deal)
    deal.status = DealStatusEnum.LOST
    deal.probability = 0
    deal.lost_reason = data.reason
    deal.closed_at = utc_now()
    stage_activity(
        db,
        tenant_id=tenant_id,
        kind="system",
        subject=f"Deal lost: {data.reason}",
        created_by=current_user.id,
        contact_id=deal.contact_id,
        company_id=deal.company_id,
        deal_id=deal.id,
    )
    await db.commit()
    await db.refresh(deal)
    return DealResponse.model_validate(deal)


@router.delete("/{deal_id}")
async def delete_deal(
    deal_id: UUID,
    current_user: User = Depends(require_role(*DELETE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete a deal. Its tasks and timeline entries stay, unlinked from the deal."""
    deal = await _load(db, deal_id, tenant_id)
    await db.delete(deal)
    await db.commit()
    return {"status": "deleted"}
