"""Sales pipelines and their ordered stages."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import Deal, DealStatusEnum, Pipeline, User
from app.schemas.crm import PipelineCreate, PipelineResponse, PipelineUpdate
from app.security.feature_gate import require_crm_module
from app.security.permissions import WRITE_ROLES
from app.security.security import get_current_tenant_id, get_current_user, require_role
from app.services.forecast import stage_probability

router = APIRouter(prefix="/pipelines", tags=["Pipelines"], dependencies=[Depends(require_crm_module)])


def _to_response(pipeline: Pipeline) -> PipelineResponse:
    return PipelineResponse(
        id=pipeline.id,
        name=pipeline.name,
        stages=pipeline.stages,
        created_at=pipeline.created_at,
    )


async def _load(db: AsyncSession, pipeline_id: UUID, tenant_id: UUID) -> Pipeline:
    result = await db.execute(select(Pipeline).where(Pipeline.id == pipeline_id, Pipeline.tenant_id == tenant_id))
    pipeline = result.scalar_one_or_none()
    if pipeline is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pipeline not found")
    return pipeline


@router.get("", response_model=list[PipelineResponse])
async def list_pipelines(
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """List the workspace's pipelines, oldest first."""
    rows = await db.execute(select(Pipeline).where(Pipeline.tenant_id == tenant_id).order_by(Pipeline.created_at, Pipeline.id))
    return [_to_response(p) for p in rows.scalars().all()]


@router.post("", response_model=PipelineResponse, status_code=status.HTTP_201_CREATED)
async def create_pipeline(
    data: PipelineCreate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Create a pipeline. Without stages it starts with New, Qualified, Proposal and Negotiation."""
    pipeline = Pipeline(
        tenant_id=tenant_id,
        name=data.name.strip(),
        stages=[stage.model_dump() for stage in data.stages],
    )
    db.add(pipeline)
    await db.commit()
    await db.refresh(pipeline)
    return _to_response(pipeline)


@router.get("/{pipeline_id}", response_model=PipelineResponse)
async def get_pipeline(
    pipeline_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get one pipeline."""
    return _to_response(await _load(db, pipeline_id, tenant_id))


@router.patch("/{pipeline_id}", response_model=PipelineResponse)
async def update_pipeline(
    pipeline_id: UUID,
    data: PipelineUpdate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Rename a pipeline or change its stages.

    A stage cannot be removed while open deals are in it. When a stage's probability changes,
    open deals in that stage take the new probability.
    """
    pipeline = await _load(db, pipeline_id, tenant_id)
    changes = data.model_dump(exclude_unset=True)

    if "stages" in changes and changes["stages"] is not None:
        new_stages = [stage for stage in changes["stages"]]
        new_keys = {stage["key"] for stage in new_stages}
        open_deals = (
            await db.execute(
                select(Deal).where(
                    Deal.tenant_id == tenant_id,
                    Deal.pipeline_id == pipeline_id,
                    Deal.status == DealStatusEnum.OPEN,
                )
            )
        ).scalars().all()
        blocked = sorted({d.stage_key for d in open_deals if d.stage_key not in new_keys})
        if blocked:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Open deals are still in stage(s): {', '.join(blocked)}. Move them before removing the stage.",
            )
        for deal in open_deals:
            probability = stage_probability(new_stages, deal.stage_key)
            if probability is not None:
                deal.probability = probability
        pipeline.stages = new_stages

    if "name" in changes and changes["name"] is not None:
        pipeline.name = changes["name"].strip()

    await db.commit()
    await db.refresh(pipeline)
    return _to_response(pipeline)
