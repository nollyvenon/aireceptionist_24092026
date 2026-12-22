"""AI receptionist conversation API: lifecycle, transcripts, transfers, settings and metrics."""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from app.middleware.auth import get_current_user
from app.models.ai_conversation import AIConversation, ConversationMessage, ConversationStatus
from app.models.user import User
from app.services import ai_conversation_service as svc
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/api/v1/ai", tags=["ai-conversations"])


def _not_found(detail: str = "Conversation not found") -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


def _conflict(exc: Exception) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))


def _provider_error(exc: Exception) -> HTTPException:
    if isinstance(exc, svc.AIProviderNotConfiguredError):
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


def _require_text(value, field: str, max_length: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > max_length:
        raise HTTPException(
            status_code=422,
            detail=f"{field} is required (1 to {max_length} characters)",
        )
    return value.strip()


# --- Conversation lifecycle ---------------------------------------------------

@router.post("/conversation/start", status_code=status.HTTP_201_CREATED)
def start_conversation(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Start a conversation for a customer (optional) on a channel"""
    channel = _require_text(payload.get("channel"), "channel", 50)
    customer_id = payload.get("customer_id")
    try:
        customer_uuid = UUID(str(customer_id)) if customer_id else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="customer_id must be a UUID") from exc
    try:
        conversation = svc.start_conversation(db, current_user.organization_id, customer_uuid, channel)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return svc.conversation_view(conversation)


@router.post("/conversation/{conversation_id}/message")
def send_message(
    conversation_id: UUID,
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Send a customer message and receive the AI reply"""
    message_type = payload.get("message_type", "user")
    if message_type != "user":
        raise HTTPException(status_code=422, detail="message_type must be 'user'")
    content = _require_text(payload.get("content"), "content", 4000)
    try:
        conversation = svc.require_conversation(db, current_user.organization_id, conversation_id)
    except LookupError as exc:
        raise _not_found() from exc
    settings = svc.get_or_create_settings(db, current_user.organization_id)
    try:
        user_msg, assistant_msg = svc.exchange_message(db, conversation, settings, content)
    except svc.ConversationStateError as exc:
        raise _conflict(exc) from exc
    except (svc.AIProviderNotConfiguredError, svc.AIProviderError) as exc:
        raise _provider_error(exc) from exc
    return {
        "conversation_id": str(conversation.id),
        "user_message": svc.message_view(user_msg),
        "assistant_message": svc.message_view(assistant_msg),
    }


@router.post("/conversation/{conversation_id}/end")
def end_conversation(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """End an active conversation and record its sentiment"""
    try:
        conversation = svc.require_conversation(db, current_user.organization_id, conversation_id)
    except LookupError as exc:
        raise _not_found() from exc
    try:
        conversation = svc.end_conversation(db, conversation)
    except svc.ConversationStateError as exc:
        raise _conflict(exc) from exc
    return svc.conversation_view(conversation)


@router.post("/conversation/{conversation_id}/transfer")
def transfer_conversation(
    conversation_id: UUID,
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Hand the conversation to a human agent in the same organization"""
    try:
        agent_id = UUID(str(payload.get("agent_id")))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="agent_id must be a UUID") from exc
    reason = _require_text(payload.get("reason"), "reason", 500)
    try:
        conversation = svc.require_conversation(db, current_user.organization_id, conversation_id)
    except LookupError as exc:
        raise _not_found() from exc
    try:
        conversation = svc.transfer_conversation(db, current_user.organization_id, conversation, agent_id, reason)
    except svc.ConversationStateError as exc:
        raise _conflict(exc) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return svc.conversation_view(conversation)


@router.get("/conversation/{conversation_id}/transcript")
def get_transcript(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Full message history of a conversation, oldest first"""
    try:
        conversation = svc.require_conversation(db, current_user.organization_id, conversation_id)
    except LookupError as exc:
        raise _not_found() from exc
    messages = (
        db.query(ConversationMessage)
        .filter(ConversationMessage.conversation_id == conversation.id)
        .order_by(ConversationMessage.created_at.asc())
        .all()
    )
    return {
        "conversation": svc.conversation_view(conversation),
        "messages": [svc.message_view(m) for m in messages],
    }


@router.get("/conversation/{conversation_id}/sentiment")
def get_sentiment(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Sentiment recorded when the conversation ended (null while it is still active)"""
    try:
        conversation = svc.require_conversation(db, current_user.organization_id, conversation_id)
    except LookupError as exc:
        raise _not_found() from exc
    return {
        "conversation_id": str(conversation.id),
        "sentiment": conversation.sentiment,
        "sentiment_score": conversation.sentiment_score or {},
    }


@router.get("/conversations")
def list_conversations(
    skip: int = 0,
    limit: int = 50,
    status_filter: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List the organization's conversations, newest first"""
    if skip < 0 or limit < 1 or limit > 200:
        raise HTTPException(status_code=422, detail="skip must be >= 0 and limit between 1 and 200")
    query = db.query(AIConversation).filter(AIConversation.organization_id == current_user.organization_id)
    if status_filter:
        try:
            query = query.filter(AIConversation.status == ConversationStatus(status_filter))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Unknown status") from exc
    rows = query.order_by(AIConversation.started_at.desc()).offset(skip).limit(limit).all()
    return [svc.conversation_view(c) for c in rows]


# --- Analysis and channel entry points ----------------------------------------

@router.post("/detect-intent")
def detect_intent(
    payload: dict,
    current_user: User = Depends(get_current_user),
):
    """Classify a piece of text into a booking intent (rule-based)"""
    text = _require_text(payload.get("text"), "text", 4000)
    intent, confidence = svc.detect_intent(text)
    return {"intent": intent.value, "confidence": confidence}


@router.post("/handle-call", status_code=status.HTTP_201_CREATED)
def handle_call(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Open (or resume) the AI conversation for an incoming phone call"""
    caller_id = _require_text(payload.get("caller_id"), "caller_id", 50)
    call_id = _require_text(payload.get("call_id"), "call_id", 255)
    existing = db.query(AIConversation).filter(
        AIConversation.organization_id == current_user.organization_id,
        AIConversation.external_conversation_id == call_id,
        AIConversation.status == ConversationStatus.ACTIVE,
    ).first()
    if existing is not None:
        return svc.conversation_view(existing)
    customer = svc.find_customer_by_phone(db, current_user.organization_id, caller_id)
    conversation = svc.start_conversation(
        db, current_user.organization_id, customer.id if customer else None, "phone", external_id=call_id
    )
    return svc.conversation_view(conversation)


@router.get("/metrics")
def get_metrics(
    days: int = 30,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """AI receptionist outcomes for the window"""
    if days < 1 or days > 365:
        raise HTTPException(status_code=422, detail="days must be between 1 and 365")
    return AnalyticsService.get_ai_performance(db, current_user.organization_id, days)


@router.get("/settings")
def get_ai_settings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """The organization's AI model settings"""
    settings = svc.get_or_create_settings(db, current_user.organization_id)
    return _settings_view(settings)


@router.put("/settings")
def update_ai_settings(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update the model, temperature, token limit and system prompt"""
    unknown = sorted(set(payload) - {"model", "temperature", "max_tokens", "system_prompt"})
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown fields: {', '.join(unknown)}")
    settings = svc.get_or_create_settings(db, current_user.organization_id)
    if "model" in payload:
        model = _require_text(payload["model"], "model", 100)
        if not model.lower().startswith(svc.ALLOWED_MODEL_PREFIXES):
            raise HTTPException(
                status_code=422,
                detail=f"model must start with {', '.join(svc.ALLOWED_MODEL_PREFIXES)}",
            )
        settings.ai_model = model
    if "temperature" in payload:
        value = payload["temperature"]
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not 0 <= value <= 2:
            raise HTTPException(status_code=422, detail="temperature must be a number between 0 and 2")
        settings.ai_temperature = str(round(float(value), 2))
    if "max_tokens" in payload:
        value = payload["max_tokens"]
        if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 4000:
            raise HTTPException(status_code=422, detail="max_tokens must be an integer between 1 and 4000")
        settings.ai_max_tokens = str(value)
    if "system_prompt" in payload:
        prompt = payload["system_prompt"]
        if prompt is not None and (not isinstance(prompt, str) or len(prompt) > 5000):
            raise HTTPException(status_code=422, detail="system_prompt must be text up to 5000 characters")
        settings.ai_system_prompt = prompt
    db.commit()
    db.refresh(settings)
    return _settings_view(settings)


@router.post("/test")
def test_ai(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Ask the configured model a one-off question using the organization's settings"""
    message = _require_text(payload.get("message"), "message", 4000)
    settings = svc.get_or_create_settings(db, current_user.organization_id)
    try:
        reply = svc.generate_reply(settings, [{"role": "user", "content": message}])
    except (svc.AIProviderNotConfiguredError, svc.AIProviderError) as exc:
        raise _provider_error(exc) from exc
    return {"reply": reply, "model": settings.ai_model}


def _settings_view(settings) -> dict:
    return {
        "model": settings.ai_model,
        "temperature": float(settings.ai_temperature),
        "max_tokens": int(settings.ai_max_tokens),
        "system_prompt": settings.ai_system_prompt,
    }
