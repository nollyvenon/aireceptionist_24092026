from fastapi import APIRouter, HTTPException, status, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from uuid import UUID

from app.database import get_db
from app.models.models import AIAgent, User
from app.schemas.schemas import AIAgentResponse, AIAgentCreate, AIAgentUpdate
from app.security.permissions import CONFIG_ROLES
from app.security.security import get_current_user, get_current_tenant_id, require_role

router = APIRouter(prefix="/agents", tags=["AI Agents"])


@router.get("")
async def list_agents(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """List AI agents"""
    query = select(AIAgent).where(AIAgent.tenant_id == tenant_id)

    count_result = await db.execute(
        select(func.count(AIAgent.id)).where(AIAgent.tenant_id == tenant_id)
    )
    total = count_result.scalar() or 0

    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    agents = result.scalars().all()

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [AIAgentResponse.model_validate(agent) for agent in agents]
    }


@router.post("", response_model=AIAgentResponse)
async def create_agent(
    data: AIAgentCreate,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Create AI agent"""
    agent = AIAgent(
        tenant_id=tenant_id,
        **data.model_dump()
    )
    db.add(agent)
    await db.commit()
    await db.refresh(agent)

    return AIAgentResponse.model_validate(agent)


@router.get("/{agent_id}", response_model=AIAgentResponse)
async def get_agent(
    agent_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get AI agent"""
    result = await db.execute(
        select(AIAgent).where(
            AIAgent.id == agent_id,
            AIAgent.tenant_id == tenant_id
        )
    )
    agent = result.scalar_one_or_none()

    if not agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found"
        )

    return AIAgentResponse.model_validate(agent)


@router.put("/{agent_id}", response_model=AIAgentResponse)
async def update_agent(
    agent_id: UUID,
    data: AIAgentUpdate,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Update AI agent"""
    result = await db.execute(
        select(AIAgent).where(
            AIAgent.id == agent_id,
            AIAgent.tenant_id == tenant_id
        )
    )
    agent = result.scalar_one_or_none()

    if not agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found"
        )

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(agent, field, value)

    await db.commit()
    await db.refresh(agent)

    return AIAgentResponse.model_validate(agent)
