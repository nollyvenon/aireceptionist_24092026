"""AI receptionist conversations: lifecycle, provider replies, intent and sentiment.

Replies come from a real model provider (OpenAI or Anthropic), selected by the organization's
configured model and the matching API key. When no provider can be used the service raises
AIProviderNotConfiguredError and nothing is stored, so callers see an explicit 503 rather than
a placeholder answer.

Intent detection and sentiment scoring are rule-based (keyword lists) and run locally without
a provider. They are deliberately simple; they are not a substitute for model-based analysis.
"""

import os
import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.ai_conversation import AIConversation, ConversationMessage, ConversationStatus, IntentType, MessageType
from app.models.customer import Customer
from app.models.settings import Settings
from app.models.user import User

HISTORY_LIMIT = 20
ALLOWED_MODEL_PREFIXES = ("gpt-", "claude-")


class AIProviderNotConfiguredError(RuntimeError):
    """No usable provider: the model is unsupported, the SDK is missing, or the API key is not set."""


class AIProviderError(RuntimeError):
    """The provider was reached but failed to produce a reply."""


class ConversationStateError(RuntimeError):
    """The conversation is not in a state that allows the requested action."""


# --- Provider -----------------------------------------------------------------

def _provider_settings(settings: Optional[Settings]) -> Tuple[str, float, int, str]:
    model = (settings.ai_model if settings else "gpt-4") or "gpt-4"
    temperature = float(settings.ai_temperature) if settings and settings.ai_temperature else 0.7
    max_tokens = int(settings.ai_max_tokens) if settings and settings.ai_max_tokens else 500
    system_prompt = (settings.ai_system_prompt if settings and settings.ai_system_prompt else
                     "You are the front-desk AI receptionist. Be brief, polite and helpful.")
    return model, temperature, max_tokens, system_prompt


def generate_reply(settings: Optional[Settings], history: List[Dict[str, str]]) -> str:
    """Ask the configured provider for the next assistant reply."""
    model, temperature, max_tokens, system_prompt = _provider_settings(settings)
    model_lower = model.lower()
    if model_lower.startswith("gpt-"):
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            raise AIProviderNotConfiguredError("OPENAI_API_KEY is not set")
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise AIProviderNotConfiguredError("The openai package is not installed") from exc
        try:
            client = OpenAI(api_key=api_key)
            response = client.chat.completions.create(
                model=model,
                messages=[{"role": "system", "content": system_prompt}] + history,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return response.choices[0].message.content or ""
        except Exception as exc:
            raise AIProviderError(f"OpenAI request failed: {exc}") from exc
    if model_lower.startswith("claude-"):
        api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
        if not api_key:
            raise AIProviderNotConfiguredError("ANTHROPIC_API_KEY is not set")
        try:
            from anthropic import Anthropic
        except ImportError as exc:
            raise AIProviderNotConfiguredError("The anthropic package is not installed") from exc
        try:
            client = Anthropic(api_key=api_key)
            response = client.messages.create(
                model=model,
                max_tokens=max_tokens,
                system=system_prompt,
                messages=history,
            )
            return response.content[0].text
        except Exception as exc:
            raise AIProviderError(f"Anthropic request failed: {exc}") from exc
    raise AIProviderNotConfiguredError(
        f"Model '{model}' is not supported. Use a model starting with {', '.join(ALLOWED_MODEL_PREFIXES)}"
    )


# --- Rule-based analysis ------------------------------------------------------

_INTENT_KEYWORDS: Dict[IntentType, Tuple[str, ...]] = {
    IntentType.BOOKING: ("book", "booking", "appointment", "schedule", "reserve", "slot"),
    IntentType.RESCHEDULE: ("reschedule", "move", "postpone", "change my appointment", "different time"),
    IntentType.CANCEL: ("cancel", "call off", "no longer", "won't make it"),
    IntentType.INQUIRY: ("price", "cost", "hours", "open", "where", "how much", "do you", "information"),
}

_POSITIVE_WORDS = frozenset({"thanks", "thank", "great", "good", "perfect", "love", "excellent", "happy", "helpful"})
_NEGATIVE_WORDS = frozenset({"bad", "angry", "terrible", "awful", "upset", "complaint", "wrong", "hate", "annoyed"})


def detect_intent(text: str) -> Tuple[IntentType, float]:
    """Return the best-matching intent and a confidence in [0, 1] based on keyword hits."""
    lowered = text.lower()
    scores = {
        intent: sum(1 for kw in keywords if re.search(rf"\b{re.escape(kw)}\b", lowered))
        for intent, keywords in _INTENT_KEYWORDS.items()
    }
    best_intent, best_hits = max(scores.items(), key=lambda kv: kv[1])
    if best_hits == 0:
        return IntentType.OTHER, 0.0
    total_hits = sum(scores.values())
    return best_intent, round(best_hits / total_hits, 2)


def score_sentiment(texts: List[str]) -> Tuple[str, Dict[str, float]]:
    """Lexicon-based sentiment over customer messages. Returns a label and the score breakdown."""
    words = re.findall(r"[a-z']+", " ".join(texts).lower())
    positive = sum(1 for w in words if w in _POSITIVE_WORDS)
    negative = sum(1 for w in words if w in _NEGATIVE_WORDS)
    total = positive + negative
    if total == 0:
        return "neutral", {"positive": 0.0, "negative": 0.0, "neutral": 1.0}
    pos_ratio = round(positive / total, 4)
    neg_ratio = round(negative / total, 4)
    if positive > negative:
        label = "positive"
    elif negative > positive:
        label = "negative"
    else:
        label = "neutral"
    return label, {"positive": pos_ratio, "negative": neg_ratio, "neutral": 0.0}


# --- Conversation operations --------------------------------------------------

def get_conversation(db: Session, organization_id: UUID, conversation_id: UUID) -> Optional[AIConversation]:
    return db.query(AIConversation).filter(
        AIConversation.id == conversation_id,
        AIConversation.organization_id == organization_id,
    ).first()


def require_conversation(db: Session, organization_id: UUID, conversation_id: UUID) -> AIConversation:
    conversation = get_conversation(db, organization_id, conversation_id)
    if conversation is None:
        raise LookupError("Conversation not found")
    return conversation


def require_customer(db: Session, organization_id: UUID, customer_id: Optional[UUID]) -> Optional[Customer]:
    if customer_id is None:
        return None
    customer = db.query(Customer).filter(
        Customer.id == customer_id, Customer.organization_id == organization_id
    ).first()
    if customer is None:
        raise LookupError("Customer not found")
    return customer


def start_conversation(db: Session, organization_id: UUID, customer_id: Optional[UUID], channel: str,
                       external_id: Optional[str] = None) -> AIConversation:
    require_customer(db, organization_id, customer_id)
    conversation = AIConversation(
        organization_id=organization_id,
        customer_id=customer_id,
        channel=channel,
        status=ConversationStatus.ACTIVE,
        external_conversation_id=external_id,
        started_at=datetime.utcnow(),
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


def _ensure_open(conversation: AIConversation) -> None:
    if conversation.status != ConversationStatus.ACTIVE:
        raise ConversationStateError("Conversation is not active")
    if (conversation.extra_data or {}).get("handoff"):
        raise ConversationStateError("Conversation has been transferred to a human agent")


def exchange_message(db: Session, conversation: AIConversation, settings: Optional[Settings],
                     content: str) -> Tuple[ConversationMessage, ConversationMessage]:
    """Send a customer message, obtain the reply, and store both. Nothing is stored if the provider fails."""
    _ensure_open(conversation)
    history_rows = (
        db.query(ConversationMessage)
        .filter(ConversationMessage.conversation_id == conversation.id)
        .order_by(ConversationMessage.created_at.desc())
        .limit(HISTORY_LIMIT)
        .all()
    )
    history = [{"role": m.role, "content": m.content} for m in reversed(history_rows)]
    history.append({"role": "user", "content": content})

    reply = generate_reply(settings, history)

    user_msg = ConversationMessage(
        conversation_id=conversation.id,
        message_type=MessageType.USER,
        content=content,
        role="user",
    )
    assistant_msg = ConversationMessage(
        conversation_id=conversation.id,
        message_type=MessageType.ASSISTANT,
        content=reply,
        role="assistant",
    )
    db.add_all([user_msg, assistant_msg])
    intent, confidence = detect_intent(content)
    conversation.detected_intent = intent
    conversation.intent_confidence = {intent.value: confidence}
    conversation.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(user_msg)
    db.refresh(assistant_msg)
    return user_msg, assistant_msg


def end_conversation(db: Session, conversation: AIConversation) -> AIConversation:
    if conversation.status != ConversationStatus.ACTIVE:
        raise ConversationStateError("Conversation is already closed")
    now = datetime.utcnow()
    conversation.status = ConversationStatus.COMPLETED
    conversation.ended_at = now
    conversation.updated_at = now
    customer_texts = [
        m.content for m in db.query(ConversationMessage).filter(
            ConversationMessage.conversation_id == conversation.id,
            ConversationMessage.role == "user",
        ).all()
    ]
    label, scores = score_sentiment(customer_texts)
    conversation.sentiment = label
    conversation.sentiment_score = scores
    db.commit()
    db.refresh(conversation)
    return conversation


def transfer_conversation(db: Session, organization_id: UUID, conversation: AIConversation,
                          agent_id: UUID, reason: str) -> AIConversation:
    if conversation.status != ConversationStatus.ACTIVE:
        raise ConversationStateError("Only active conversations can be transferred")
    if (conversation.extra_data or {}).get("handoff"):
        raise ConversationStateError("Conversation has already been transferred")
    agent = db.query(User).filter(
        User.id == agent_id, User.organization_id == organization_id, User.is_active.is_(True)
    ).first()
    if agent is None:
        raise LookupError("Agent not found")
    now = datetime.utcnow()
    extra = dict(conversation.extra_data or {})
    extra["handoff"] = {"agent_id": str(agent.id), "reason": reason, "at": now.isoformat()}
    conversation.extra_data = extra
    conversation.updated_at = now
    db.commit()
    db.refresh(conversation)
    return conversation


def get_or_create_settings(db: Session, organization_id: UUID) -> Settings:
    settings = db.query(Settings).filter(Settings.organization_id == organization_id).first()
    if settings is None:
        settings = Settings(organization_id=organization_id)
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings


def find_customer_by_phone(db: Session, organization_id: UUID, phone: str) -> Optional[Customer]:
    return db.query(Customer).filter(
        Customer.organization_id == organization_id, Customer.phone == phone
    ).first()


def conversation_view(c: AIConversation) -> dict:
    return {
        "id": str(c.id),
        "organization_id": str(c.organization_id),
        "customer_id": str(c.customer_id) if c.customer_id else None,
        "channel": c.channel,
        "status": c.status.value if hasattr(c.status, "value") else str(c.status),
        "detected_intent": (c.detected_intent.value if c.detected_intent else None),
        "sentiment": c.sentiment,
        "sentiment_score": c.sentiment_score or {},
        "handoff": (c.extra_data or {}).get("handoff"),
        "external_conversation_id": c.external_conversation_id,
        "started_at": c.started_at.isoformat() if c.started_at else None,
        "ended_at": c.ended_at.isoformat() if c.ended_at else None,
    }


def message_view(m: ConversationMessage) -> dict:
    return {
        "id": str(m.id),
        "role": m.role,
        "message_type": m.message_type.value if hasattr(m.message_type, "value") else str(m.message_type),
        "content": m.content,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


__all__ = [
    "AIProviderError", "AIProviderNotConfiguredError", "ConversationStateError",
    "conversation_view", "detect_intent", "end_conversation", "exchange_message", "find_customer_by_phone",
    "generate_reply", "get_conversation", "get_or_create_settings", "message_view", "require_conversation",
    "require_customer", "score_sentiment", "start_conversation", "transfer_conversation",
    "ALLOWED_MODEL_PREFIXES",
]
