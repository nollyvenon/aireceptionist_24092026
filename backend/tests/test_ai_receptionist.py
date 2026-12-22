"""AI receptionist conversation API tests"""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.models.ai_conversation import AIConversation, ConversationMessage, ConversationStatus, MessageType
from app.services import ai_conversation_service as svc


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def no_provider_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


@pytest.fixture
def fake_reply(monkeypatch):
    calls = []

    def fake(settings, history):
        calls.append(list(history))
        return "Happy to help with that."

    monkeypatch.setattr(svc, "generate_reply", fake)
    return calls


def _conversation(db, organization_id, customer_id=None, status=ConversationStatus.ACTIVE, **extra):
    conversation = AIConversation(
        id=uuid4(),
        organization_id=organization_id,
        customer_id=customer_id,
        channel="phone",
        status=status,
        **extra,
    )
    db.add(conversation)
    db.commit()
    return conversation


# --- Lifecycle -----------------------------------------------------------------

def test_start_conversation_creates_active_conversation(client: TestClient, test_token, test_customer, db):
    response = client.post(
        "/api/v1/ai/conversation/start",
        headers=_auth(test_token),
        json={"customer_id": str(test_customer.id), "channel": "phone"},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "active"
    assert body["customer_id"] == str(test_customer.id)
    assert body["channel"] == "phone"


def test_start_conversation_rejects_customer_from_another_org(client: TestClient, test_token):
    response = client.post(
        "/api/v1/ai/conversation/start",
        headers=_auth(test_token),
        json={"customer_id": str(uuid4()), "channel": "phone"},
    )
    assert response.status_code == 404


def test_send_message_returns_ai_reply_and_stores_both(
    client: TestClient, test_token, test_organization, db, fake_reply
):
    conversation = _conversation(db, test_organization.id)

    response = client.post(
        f"/api/v1/ai/conversation/{conversation.id}/message",
        headers=_auth(test_token),
        json={"content": "I'd like to book an appointment", "message_type": "user"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["assistant_message"]["content"] == "Happy to help with that."
    assert body["user_message"]["content"] == "I'd like to book an appointment"
    stored = db.query(ConversationMessage).filter(ConversationMessage.conversation_id == conversation.id).all()
    assert {m.role for m in stored} == {"user", "assistant"}
    db.refresh(conversation)
    assert conversation.detected_intent.value == "booking"


def test_send_message_without_provider_returns_503_and_stores_nothing(
    client: TestClient, test_token, test_organization, db, no_provider_key
):
    conversation = _conversation(db, test_organization.id)

    response = client.post(
        f"/api/v1/ai/conversation/{conversation.id}/message",
        headers=_auth(test_token),
        json={"content": "Hello"},
    )

    assert response.status_code == 503
    assert "OPENAI_API_KEY" in response.json()["detail"]
    assert db.query(ConversationMessage).filter(ConversationMessage.conversation_id == conversation.id).count() == 0


def test_send_message_rejects_assistant_message_type(client: TestClient, test_token, test_organization, db, fake_reply):
    conversation = _conversation(db, test_organization.id)
    response = client.post(
        f"/api/v1/ai/conversation/{conversation.id}/message",
        headers=_auth(test_token),
        json={"content": "spoof", "message_type": "assistant"},
    )
    assert response.status_code == 422


def test_send_message_to_closed_conversation_returns_409(
    client: TestClient, test_token, test_organization, db, fake_reply
):
    conversation = _conversation(db, test_organization.id, status=ConversationStatus.COMPLETED)
    response = client.post(
        f"/api/v1/ai/conversation/{conversation.id}/message",
        headers=_auth(test_token),
        json={"content": "still there?"},
    )
    assert response.status_code == 409
    assert fake_reply == []


def test_end_conversation_records_sentiment(client: TestClient, test_token, test_organization, db, fake_reply):
    conversation = _conversation(db, test_organization.id)
    client.post(
        f"/api/v1/ai/conversation/{conversation.id}/message",
        headers=_auth(test_token),
        json={"content": "thanks, that was great and helpful"},
    )

    response = client.post(f"/api/v1/ai/conversation/{conversation.id}/end", headers=_auth(test_token))

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["ended_at"] is not None
    assert body["sentiment"] == "positive"


def test_end_conversation_twice_returns_409(client: TestClient, test_token, test_organization, db):
    conversation = _conversation(db, test_organization.id, status=ConversationStatus.COMPLETED)
    response = client.post(f"/api/v1/ai/conversation/{conversation.id}/end", headers=_auth(test_token))
    assert response.status_code == 409


def test_transcript_lists_messages_in_order(client: TestClient, test_token, test_organization, db, fake_reply):
    conversation = _conversation(db, test_organization.id)
    client.post(f"/api/v1/ai/conversation/{conversation.id}/message", headers=_auth(test_token), json={"content": "Hi"})

    response = client.get(f"/api/v1/ai/conversation/{conversation.id}/transcript", headers=_auth(test_token))

    assert response.status_code == 200
    messages = response.json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"]


def test_sentiment_endpoint_returns_stored_sentiment(client: TestClient, test_token, test_organization, db):
    conversation = _conversation(
        db, test_organization.id, status=ConversationStatus.COMPLETED,
        sentiment="negative", sentiment_score={"positive": 0.0, "negative": 1.0, "neutral": 0.0},
    )
    response = client.get(f"/api/v1/ai/conversation/{conversation.id}/sentiment", headers=_auth(test_token))

    assert response.status_code == 200
    assert response.json()["sentiment"] == "negative"


def test_list_conversations_filters_by_status(client: TestClient, test_token, test_organization, db):
    _conversation(db, test_organization.id)
    _conversation(db, test_organization.id, status=ConversationStatus.COMPLETED)

    response = client.get("/api/v1/ai/conversations?status_filter=completed", headers=_auth(test_token))

    assert response.status_code == 200
    assert [c["status"] for c in response.json()] == ["completed"]


def test_list_conversations_rejects_unknown_status(client: TestClient, test_token):
    response = client.get("/api/v1/ai/conversations?status_filter=nope", headers=_auth(test_token))
    assert response.status_code == 422


def test_transcript_not_found_returns_404(client: TestClient, test_token):
    response = client.get(f"/api/v1/ai/conversation/{uuid4()}/transcript", headers=_auth(test_token))
    assert response.status_code == 404


# --- Analysis and channels -----------------------------------------------------

@pytest.mark.parametrize("text,intent", [
    ("I need to book an appointment", "booking"),
    ("Please reschedule my visit", "reschedule"),
    ("I want to cancel", "cancel"),
    ("How much does it cost?", "inquiry"),
    ("Blue sky", "other"),
])
def test_detect_intent_classifies_text(client: TestClient, test_token, text, intent):
    response = client.post("/api/v1/ai/detect-intent", headers=_auth(test_token), json={"text": text})

    assert response.status_code == 200
    assert response.json()["intent"] == intent


def test_handle_call_opens_conversation_for_known_caller(client: TestClient, test_token, test_customer):
    call_id = f"call_{uuid4().hex[:8]}"
    response = client.post(
        "/api/v1/ai/handle-call",
        headers=_auth(test_token),
        json={"caller_id": test_customer.phone, "call_id": call_id},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["customer_id"] == str(test_customer.id)
    assert body["external_conversation_id"] == call_id


def test_handle_call_resumes_existing_active_call(client: TestClient, test_token):
    payload = {"caller_id": "+15550009999", "call_id": f"call_{uuid4().hex[:8]}"}
    first = client.post("/api/v1/ai/handle-call", headers=_auth(test_token), json=payload).json()
    second = client.post("/api/v1/ai/handle-call", headers=_auth(test_token), json=payload)

    assert second.status_code == 201
    assert second.json()["id"] == first["id"]


def test_transfer_to_human_records_handoff_and_blocks_ai(
    client: TestClient, test_token, test_organization, test_user, db, fake_reply
):
    conversation = _conversation(db, test_organization.id)

    response = client.post(
        f"/api/v1/ai/conversation/{conversation.id}/transfer",
        headers=_auth(test_token),
        json={"agent_id": str(test_user.id), "reason": "Customer request"},
    )
    assert response.status_code == 200
    assert response.json()["handoff"]["agent_id"] == str(test_user.id)

    blocked = client.post(
        f"/api/v1/ai/conversation/{conversation.id}/message",
        headers=_auth(test_token),
        json={"content": "hello?"},
    )
    assert blocked.status_code == 409
    assert fake_reply == []


def test_transfer_to_unknown_agent_returns_404(client: TestClient, test_token, test_organization, db):
    conversation = _conversation(db, test_organization.id)
    response = client.post(
        f"/api/v1/ai/conversation/{conversation.id}/transfer",
        headers=_auth(test_token),
        json={"agent_id": str(uuid4()), "reason": "Customer request"},
    )
    assert response.status_code == 404


# --- Metrics, settings and test call -------------------------------------------

def test_metrics_report_conversation_outcomes(client: TestClient, test_token, test_organization, db):
    _conversation(db, test_organization.id, status=ConversationStatus.COMPLETED)
    _conversation(db, test_organization.id)

    response = client.get("/api/v1/ai/metrics", headers=_auth(test_token))

    assert response.status_code == 200
    body = response.json()
    assert body["conversations"] == 2
    assert body["completed"] == 1


def test_settings_round_trip(client: TestClient, test_token):
    response = client.put(
        "/api/v1/ai/settings",
        headers=_auth(test_token),
        json={"model": "gpt-4", "temperature": 0.4, "max_tokens": 300},
    )
    assert response.status_code == 200
    assert response.json() == {"model": "gpt-4", "temperature": 0.4, "max_tokens": 300, "system_prompt": None}

    read = client.get("/api/v1/ai/settings", headers=_auth(test_token))
    assert read.json()["max_tokens"] == 300


@pytest.mark.parametrize("payload", [
    {"model": "llama-3"},
    {"temperature": 3},
    {"max_tokens": 0},
    {"unknown": 1},
])
def test_settings_reject_invalid_values(client: TestClient, test_token, payload):
    response = client.put("/api/v1/ai/settings", headers=_auth(test_token), json=payload)
    assert response.status_code == 422


def test_test_endpoint_uses_configured_provider(client: TestClient, test_token, fake_reply):
    response = client.post("/api/v1/ai/test", headers=_auth(test_token), json={"message": "Can I book?"})

    assert response.status_code == 200
    assert response.json()["reply"] == "Happy to help with that."


def test_test_endpoint_without_provider_returns_503(client: TestClient, test_token, no_provider_key):
    response = client.post("/api/v1/ai/test", headers=_auth(test_token), json={"message": "Can I book?"})
    assert response.status_code == 503


# --- Service unit tests ----------------------------------------------------------

def test_generate_reply_rejects_unsupported_model(monkeypatch):
    settings = type("S", (), {"ai_model": "llama-3", "ai_temperature": "0.7", "ai_max_tokens": "100",
                              "ai_system_prompt": None})()
    with pytest.raises(svc.AIProviderNotConfiguredError):
        svc.generate_reply(settings, [{"role": "user", "content": "hi"}])


def test_sentiment_is_neutral_without_signal():
    assert svc.score_sentiment(["the sky is blue"]) == ("neutral", {"positive": 0.0, "negative": 0.0, "neutral": 1.0})


def test_sentiment_negative_when_negative_words_dominate():
    label, scores = svc.score_sentiment(["this is terrible and I am angry", "great"])
    assert label == "negative"
    assert scores["negative"] > scores["positive"]


def test_message_type_enum_values_match_api():
    assert MessageType.USER.value == "user"
