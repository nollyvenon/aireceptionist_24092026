from fastapi import APIRouter, File, Form, HTTPException, status, Depends, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from pathlib import PurePosixPath
from typing import Optional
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
from app.services.document_text import MAX_UPLOAD_BYTES, DocumentParseError, extract_text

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


@router.post("/upload", response_model=KnowledgeBaseDocResponse, status_code=status.HTTP_201_CREATED)
async def upload_doc(
    file: UploadFile = File(...),
    title: Optional[str] = Form(None, max_length=500),
    ai_agent_id: Optional[UUID] = Form(None),
    tags: Optional[str] = Form(None, max_length=1000),
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Upload a PDF, DOCX, TXT or Markdown file and store its extracted text for the agent."""
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    try:
        extracted = extract_text(file.filename, data)
    except DocumentParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    await ensure_reference(db, AIAgent, ai_agent_id, tenant_id)

    stem = PurePosixPath(file.filename or "").stem.strip()
    doc_title = (title or "").strip() or stem or "Untitled document"
    tag_list = [tag.strip() for tag in (tags or "").split(",") if tag.strip()]

    doc = KnowledgeBaseDoc(
        tenant_id=tenant_id,
        ai_agent_id=ai_agent_id,
        title=doc_title[:500],
        content=extracted.text,
        document_type=extracted.document_type,
        tags=tag_list,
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
