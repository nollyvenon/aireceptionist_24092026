"""The inbox: conversations with contacts, their messages, replies and internal notes."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import Contact, Conversation, Message, User
from app.schemas.messaging import (
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationResponse,
    ConversationUpdate,
    MessageCreate,
    MessageResponse,
    NoteCreate,
)
from app.security.audit import record_audit
from app.security.feature_gate import require_messaging_module
from app.security.permissions import WRITE_ROLES
from app.security.references import ensure_reference
from app.security.security import get_current_tenant_id, get_current_user, require_role
from app.services.clock import utc_now
from app.services.messaging import MessageBlockedError, send_message, store_note

router = APIRouter(
    prefix="/conversations",
    tags=["Inbox"],
    dependencies=[Depends(require_messaging_module)],
)


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")


def _to_response(conversation: Conversation, contact: Contact) -> ConversationResponse:
    name = " ".join(part for part in (contact.first_name, contact.last_name) if part)
    return ConversationResponse(
        id=conversation.id,
        contact_id=conversation.contact_id,
        contact_name=name,
        channel=conversation.channel,
        status=conversation.status,
        priority=conversation.priority,
        assignee_id=conversation.assignee_id,
        unread_count=conversation.unread_count,
        last_message_at=conversation.last_message_at,
    )


async def _load(db: AsyncSession, tenant_id: UUID, conversation_id: UUID) -> tuple[Conversation, Contact]:
    result = await db.execute(
        select(Conversation, Contact)
        .join(Contact, Contact.id == Conversation.contact_id)
        .where(Conversation.id == conversation_id, Conversation.tenant_id == tenant_id)
    )
    row = result.one_or_none()
    if row is None:
        raise _not_found()
    return row[0], row[1]


@router.get("", response_model=ConversationListResponse)
async def list_conversations(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status_filter: str | None = Query(None, alias="status"),
    assignee_id: UUID | None = Query(None),
    queue: str | None = Query(None, description="all, unassigned or mine"),
    unread_only: bool = Query(False),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Conversations with unread messages first, then the most recent activity."""
    filters = [Conversation.tenant_id == tenant_id]
    if status_filter is not None:
        if status_filter not in ("open", "closed"):
            raise HTTPException(status_code=422, detail="Unknown conversation status")
        filters.append(Conversation.status == status_filter)
    if assignee_id is not None:
        filters.append(Conversation.assignee_id == assignee_id)
    if queue is not None:
        if queue not in ("all", "unassigned", "mine"):
            raise HTTPException(status_code=422, detail="Unknown queue")
        if queue == "unassigned":
            filters.append(Conversation.assignee_id.is_(None))
        elif queue == "mine":
            filters.append(Conversation.assignee_id == current_user.id)
    if unread_only:
        filters.append(Conversation.unread_count > 0)
    total = (await db.execute(select(func.count(Conversation.id)).where(*filters))).scalar() or 0
    rows = await db.execute(
        select(Conversation, Contact)
        .join(Contact, Contact.id == Conversation.contact_id)
        .where(*filters)
        .order_by(
            (Conversation.unread_count > 0).desc(),
            Conversation.last_message_at.desc().nulls_last(),
            Conversation.id,
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = [_to_response(conversation, contact) for conversation, contact in rows.all()]
    return ConversationListResponse(total=int(total), page=page, page_size=page_size, items=items)


@router.get("/{conversation_id}", response_model=ConversationDetailResponse)
async def get_conversation(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    conversation, contact = await _load(db, tenant_id, conversation_id)
    messages = (
        await db.execute(
            select(Message)
            .where(Message.conversation_id == conversation.id)
            .order_by(Message.created_at, Message.id)
        )
    ).scalars().all()
    base = _to_response(conversation, contact)
    return ConversationDetailResponse(
        **base.model_dump(),
        messages=[MessageResponse.model_validate(message) for message in messages],
    )


@router.patch("/{conversation_id}", response_model=ConversationResponse)
async def update_conversation(
    request: Request,
    conversation_id: UUID,
    request_body: ConversationUpdate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    conversation, contact = await _load(db, tenant_id, conversation_id)
    sent = request_body.model_fields_set
    changes: dict = {}
    if "status" in sent and request_body.status is not None:
        changes["status"] = request_body.status
    if "priority" in sent and request_body.priority is not None:
        changes["priority"] = request_body.priority
    if "assignee_id" in sent:
        await ensure_reference(db, User, request_body.assignee_id, tenant_id)
        changes["assignee_id"] = request_body.assignee_id
    for field, value in changes.items():
        setattr(conversation, field, value)
    if changes:
        await record_audit(
            db,
            request=request,
            tenant_id=tenant_id,
            user_id=current_user.id,
            action="conversation.update",
            resource_type="conversation",
            resource_id=str(conversation.id),
            changes={key: str(value) if value is not None else None for key, value in changes.items()},
        )
    await db.commit()
    return _to_response(conversation, contact)


@router.post("/{conversation_id}/read", response_model=ConversationResponse)
async def mark_read(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    conversation, contact = await _load(db, tenant_id, conversation_id)
    conversation.unread_count = 0
    await db.commit()
    return _to_response(conversation, contact)


@router.post("/{conversation_id}/messages", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
async def reply(
    conversation_id: UUID,
    data: MessageCreate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Send a reply on the conversation's channel. A blocked send is refused with the reason and nothing is stored."""
    conversation, contact = await _load(db, tenant_id, conversation_id)
    if conversation.status != "open":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Reopen the conversation before replying")
    try:
        message = await send_message(
            db,
            tenant_id=tenant_id,
            contact=contact,
            channel=conversation.channel,
            body=data.body,
            subject=data.subject,
            moment=utc_now(),
            author_user_id=current_user.id,
        )
    except MessageBlockedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    await db.commit()
    return MessageResponse.model_validate(message)


@router.post("/{conversation_id}/notes", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
async def add_note(
    conversation_id: UUID,
    data: NoteCreate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    conversation, _ = await _load(db, tenant_id, conversation_id)
    note = await store_note(
        db,
        tenant_id=tenant_id,
        conversation=conversation,
        body=data.body,
        author_user_id=current_user.id,
        moment=utc_now(),
    )
    await db.commit()
    return MessageResponse.model_validate(note)
