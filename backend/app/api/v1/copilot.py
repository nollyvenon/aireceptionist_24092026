"""AI copilot: next-best-action for leads and deals, call summaries, and reply drafts for the inbox.

Every action returns text for a person to read. Nothing here changes a record or sends a message.
The module is off until COPILOT_MODULE_ENABLED is set, and every action needs a write role, because each one
uses the workspace's AI connection and its daily allowance.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import User
from app.schemas.copilot import (
    CallSummaryResponse,
    CopilotHistoryItem,
    CopilotHistoryResponse,
    LimitUpdate,
    NextActionsResponse,
    ReplyDraftRequest,
    ReplyDraftResponse,
    UsageResponse,
)
from app.security.feature_gate import require_copilot_module
from app.security.permissions import CONFIG_ROLES, WRITE_ROLES
from app.security.security import get_current_tenant_id, require_role
from app.services import copilot_service
from app.services.copilot_errors import (
    CopilotError,
    CopilotLimitReached,
    CopilotNothingToSend,
    CopilotNotFound,
    CopilotProviderError,
    CopilotUnavailable,
)
from app.services.copilot_service import Actor

router = APIRouter(prefix="/copilot", tags=["AI Copilot"], dependencies=[Depends(require_copilot_module)])

_STATUS_BY_ERROR: tuple[tuple[type[CopilotError], int], ...] = (
    (CopilotNotFound, status.HTTP_404_NOT_FOUND),
    (CopilotNothingToSend, status.HTTP_422_UNPROCESSABLE_ENTITY),
    (CopilotLimitReached, status.HTTP_429_TOO_MANY_REQUESTS),
    (CopilotUnavailable, status.HTTP_503_SERVICE_UNAVAILABLE),
    (CopilotProviderError, status.HTTP_502_BAD_GATEWAY),
)


def _http_error(exc: CopilotError) -> HTTPException:
    for error_type, code in _STATUS_BY_ERROR:
        if isinstance(exc, error_type):
            return HTTPException(status_code=code, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Internal server error")


def _actor(request: Request, user: User) -> Actor:
    return Actor(
        user_id=user.id,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


@router.post("/leads/{lead_id}/next-actions", response_model=NextActionsResponse)
async def lead_next_actions(
    lead_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Up to three next steps for a lead, with the reason for each."""
    try:
        suggestions = await copilot_service.suggest_next_actions(
            db, tenant_id=tenant_id, actor=_actor(request, current_user), subject_type="lead", subject_id=lead_id
        )
    except CopilotError as exc:
        raise _http_error(exc) from exc
    return NextActionsResponse(suggestions=suggestions)


@router.post("/deals/{deal_id}/next-actions", response_model=NextActionsResponse)
async def deal_next_actions(
    deal_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Up to three next steps for a deal, with the reason for each."""
    try:
        suggestions = await copilot_service.suggest_next_actions(
            db, tenant_id=tenant_id, actor=_actor(request, current_user), subject_type="deal", subject_id=deal_id
        )
    except CopilotError as exc:
        raise _http_error(exc) from exc
    return NextActionsResponse(suggestions=suggestions)


@router.post("/calls/{call_id}/summary", response_model=CallSummaryResponse)
async def call_summary(
    call_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """A short summary of a call's transcript. The call record keeps its own summary."""
    try:
        summary = await copilot_service.summarize_call(
            db, tenant_id=tenant_id, actor=_actor(request, current_user), call_id=call_id
        )
    except CopilotError as exc:
        raise _http_error(exc) from exc
    return CallSummaryResponse(summary=summary)


@router.post("/conversations/{conversation_id}/reply-draft", response_model=ReplyDraftResponse)
async def reply_draft(
    conversation_id: UUID,
    request: Request,
    data: ReplyDraftRequest | None = None,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """A reply for the conversation's channel, written from its thread. Nothing is sent."""
    try:
        draft = await copilot_service.draft_reply(
            db,
            tenant_id=tenant_id,
            actor=_actor(request, current_user),
            conversation_id=conversation_id,
            instruction=data.instruction if data else None,
        )
    except CopilotError as exc:
        raise _http_error(exc) from exc
    return ReplyDraftResponse(**draft)


@router.get("/usage", response_model=UsageResponse)
async def get_usage(
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """The workspace's daily copilot limit and how much of it the last 24 hours have used."""
    return UsageResponse.from_usage(await copilot_service.usage(db, tenant_id=tenant_id))


@router.put("/limit", response_model=UsageResponse)
async def set_limit(
    data: LimitUpdate,
    request: Request,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Set the workspace's own daily limit. Zero switches copilot calls off for the workspace."""
    usage = await copilot_service.set_daily_limit(
        db, tenant_id=tenant_id, actor=_actor(request, current_user), daily_limit=data.daily_limit
    )
    return UsageResponse.from_usage(usage)


@router.get("/history", response_model=CopilotHistoryResponse)
async def list_history(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """The workspace's copilot attempts, newest first. Metadata only: no prompt or reply text."""
    total, rows = await copilot_service.history(db, tenant_id=tenant_id, page=page, page_size=page_size)
    return CopilotHistoryResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=[CopilotHistoryItem.model_validate(row) for row in rows],
    )
