"""Message templates: reusable subject and body text that campaigns start from.

Templates are workspace data. Editing or deleting one never changes a campaign or a message that
already used it, because campaigns copy the text when they are written.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import MessageTemplate, User
from app.schemas.messaging import (
    TemplateCreate,
    TemplateListResponse,
    TemplateResponse,
    TemplateUpdate,
    check_channel_content,
)
from app.security.audit import record_audit
from app.security.feature_gate import require_messaging_module
from app.security.permissions import DELETE_ROLES, WRITE_ROLES
from app.security.security import get_current_tenant_id, get_current_user, require_role

router = APIRouter(
    prefix="/message-templates",
    tags=["Message templates"],
    dependencies=[Depends(require_messaging_module)],
)

DUPLICATE_NAME = "A template with this name already exists"


async def _load(db: AsyncSession, tenant_id: UUID, template_id: UUID) -> MessageTemplate:
    result = await db.execute(
        select(MessageTemplate).where(MessageTemplate.id == template_id, MessageTemplate.tenant_id == tenant_id)
    )
    template = result.scalar_one_or_none()
    if template is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    return template


async def _name_taken(db: AsyncSession, tenant_id: UUID, name: str, exclude_id: UUID | None = None) -> bool:
    query = select(MessageTemplate.id).where(MessageTemplate.tenant_id == tenant_id, MessageTemplate.name == name)
    if exclude_id is not None:
        query = query.where(MessageTemplate.id != exclude_id)
    return (await db.execute(query)).first() is not None


def _audit_changes(template: MessageTemplate, extra: dict) -> dict:
    return {"name": template.name, "channel": template.channel, **extra}


@router.get("", response_model=TemplateListResponse)
async def list_templates(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    channel: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    filters = [MessageTemplate.tenant_id == tenant_id]
    if channel is not None:
        if channel not in ("sms", "email", "whatsapp"):
            raise HTTPException(status_code=422, detail="Unknown channel")
        filters.append(MessageTemplate.channel == channel)
    total = (await db.execute(select(func.count(MessageTemplate.id)).where(*filters))).scalar() or 0
    rows = (
        await db.execute(
            select(MessageTemplate)
            .where(*filters)
            .order_by(MessageTemplate.name, MessageTemplate.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    items = [TemplateResponse.model_validate(row) for row in rows]
    return TemplateListResponse(total=int(total), page=page, page_size=page_size, items=items)


@router.post("", response_model=TemplateResponse, status_code=status.HTTP_201_CREATED)
async def create_template(
    request: Request,
    data: TemplateCreate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    name = data.name.strip()
    if await _name_taken(db, tenant_id, name):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=DUPLICATE_NAME)
    template = MessageTemplate(
        tenant_id=tenant_id,
        created_by=current_user.id,
        name=name,
        channel=data.channel,
        subject=data.subject,
        body=data.body,
    )
    db.add(template)
    await db.flush()
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="message_template.create",
        resource_type="message_template",
        resource_id=str(template.id),
        changes=_audit_changes(template, {}),
    )
    await db.commit()
    await db.refresh(template)
    return TemplateResponse.model_validate(template)


@router.patch("/{template_id}", response_model=TemplateResponse)
async def update_template(
    template_id: UUID,
    request: Request,
    data: TemplateUpdate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    template = await _load(db, tenant_id, template_id)
    sent = data.model_fields_set
    channel = data.channel if "channel" in sent and data.channel is not None else template.channel
    subject = data.subject if "subject" in sent else template.subject
    body = data.body if "body" in sent and data.body is not None else template.body
    try:
        check_channel_content(channel, subject, body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if "name" in sent and data.name is not None:
        new_name = data.name.strip()
        if await _name_taken(db, tenant_id, new_name, exclude_id=template.id):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=DUPLICATE_NAME)
        template.name = new_name
    template.channel = channel
    template.subject = subject.strip() if subject and subject.strip() else None
    template.body = body
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="message_template.update",
        resource_type="message_template",
        resource_id=str(template.id),
        changes=_audit_changes(template, {"fields": sorted(sent)}),
    )
    await db.commit()
    await db.refresh(template)
    return TemplateResponse.model_validate(template)


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_template(
    template_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(*DELETE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    template = await _load(db, tenant_id, template_id)
    changes = _audit_changes(template, {})
    resource_id = str(template.id)
    await db.delete(template)
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="message_template.delete",
        resource_type="message_template",
        resource_id=resource_id,
        changes=changes,
    )
    await db.commit()
    return None
