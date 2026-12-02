from fastapi import APIRouter, HTTPException, status, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from uuid import UUID

from app.database import get_db
from app.models.models import AIAgent, KnowledgeBaseDoc, User
from app.schemas.schemas import (
    KnowledgeBaseDocResponse, KnowledgeBaseDocListResponse,
    KnowledgeBaseDocCreate
)
from app.security.permissions import DELETE_ROLES, WRITE_ROLES
from app.security.references import ensure_reference
from app.security.security import get_current_user, get_current_tenant_id, require_role

router = APIRouter(prefix="/knowledge-base", tags=["Knowledge Base"])


@router.get("", response_model=KnowledgeBaseDocListResponse)
async def list_docs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """List knowledge base documents"""
    query = select(KnowledgeBaseDoc).where(KnowledgeBaseDoc.tenant_id == tenant_id)

    count_result = await db.execute(
        select(func.count(KnowledgeBaseDoc.id)).where(
            KnowledgeBaseDoc.tenant_id == tenant_id
        )
    )
    total = count_result.scalar() or 0

    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    docs = result.scalars().all()

    return KnowledgeBaseDocListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=[KnowledgeBaseDocResponse.model_validate(doc) for doc in docs]
    )


@router.post("", response_model=KnowledgeBaseDocResponse)
async def create_doc(
    data: KnowledgeBaseDocCreate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Create knowledge base document"""
    await ensure_reference(db, AIAgent, data.ai_agent_id, tenant_id)

    doc = KnowledgeBaseDoc(
        tenant_id=tenant_id,
        **data.model_dump()
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)

    return KnowledgeBaseDocResponse.model_validate(doc)


@router.get("/{doc_id}", response_model=KnowledgeBaseDocResponse)
async def get_doc(
    doc_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get knowledge base document"""
    result = await db.execute(
        select(KnowledgeBaseDoc).where(
            KnowledgeBaseDoc.id == doc_id,
            KnowledgeBaseDoc.tenant_id == tenant_id
        )
    )
    doc = result.scalar_one_or_none()

    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found"
        )

    return KnowledgeBaseDocResponse.model_validate(doc)


@router.delete("/{doc_id}")
async def delete_doc(
    doc_id: UUID,
    current_user: User = Depends(require_role(*DELETE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete knowledge base document"""
    result = await db.execute(
        select(KnowledgeBaseDoc).where(
            KnowledgeBaseDoc.id == doc_id,
            KnowledgeBaseDoc.tenant_id == tenant_id
        )
    )
    doc = result.scalar_one_or_none()

    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found"
        )

    await db.delete(doc)
    await db.commit()

    return {"status": "deleted"}
