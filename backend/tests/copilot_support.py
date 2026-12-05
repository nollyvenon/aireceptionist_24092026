"""Helpers for the copilot tests: a recording OpenAI transport and direct record builders.

The OpenAI SDK is real. Only its HTTP transport is replaced, so every request the copilot makes is
serialized by the SDK and captured here exactly as it would leave the process.
"""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import pytest
from openai import OpenAI
from sqlalchemy.orm import Session

from app.models.models import (
    Activity,
    Call,
    Company,
    Contact,
    Conversation,
    Deal,
    Lead,
    Message,
    Pipeline,
)
from app.services import ai_service
from tests.support import sync_engine

OPENAI_KEY = "sk-" + "c" * 24


class RecordingOpenAI:
    """Answers OpenAI chat requests with a scripted reply and keeps each request body it received."""

    def __init__(self, reply: str | None = None, *, status: int = 200) -> None:
        self.reply = reply
        self.status = status
        self.bodies: list[dict] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"message": "upstream", "type": "server_error"}})
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 0,
                "model": "test-model",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": self.reply},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    def sent_text(self) -> str:
        """Every message content sent to the provider, joined. Used to assert what left the process."""
        return "\n".join(
            message["content"] for body in self.bodies for message in body["messages"]
        )

    def user_prompt(self) -> str:
        """The user message of the most recent request."""
        return self.bodies[-1]["messages"][-1]["content"]


@pytest.fixture
def openai_api(monkeypatch: pytest.MonkeyPatch) -> RecordingOpenAI:
    """Route the workspace's OpenAI client to a recording transport. Retries are off, so failures surface at once."""
    fake = RecordingOpenAI()
    transport = httpx.MockTransport(fake.handler)

    def build(api_key: str) -> OpenAI:
        return OpenAI(api_key=api_key, http_client=httpx.Client(transport=transport), max_retries=0)

    monkeypatch.setattr(ai_service, "OpenAI", build)
    return fake


def _write(*objects) -> None:
    with Session(sync_engine) as session:
        session.add_all(objects)
        session.commit()


def make_contact(tenant_id: UUID, *, first_name: str = "Ada", last_name: str | None = "Lovelace",
                 email: str | None = "ada@example.com", phone: str | None = "+44 7700 900123") -> UUID:
    contact_id = uuid4()
    _write(Contact(id=contact_id, tenant_id=tenant_id, first_name=first_name, last_name=last_name, email=email, phone=phone))
    return contact_id


def make_company(tenant_id: UUID, name: str = "Analytical Engines Ltd") -> UUID:
    company_id = uuid4()
    _write(Company(id=company_id, tenant_id=tenant_id, name=name))
    return company_id


def make_lead(tenant_id: UUID, *, contact_id: UUID | None = None, score: int = 40,
              score_override: int | None = None, score_factors: list | None = None,
              status: str = "qualified", phone: str | None = "+44 7700 900123") -> UUID:
    lead_id = uuid4()
    _write(
        Lead(
            id=lead_id,
            tenant_id=tenant_id,
            contact_id=contact_id,
            first_name="Ada",
            last_name="Lovelace",
            email="ada@example.com",
            phone=phone,
            company_name="Analytical Engines Ltd",
            source="referral",
            status=status,
            score=score,
            score_override=score_override,
            score_factors=[{"rule": "has_email", "points": 20}] if score_factors is None else score_factors,
            custom_fields={"notes": "never sent"},
            created_at=datetime(2026, 11, 1, 9, 0),
        )
    )
    return lead_id


DEFAULT_STAGES = [
    {"key": "qualify", "name": "Qualify", "probability": 20},
    {"key": "proposal", "name": "Proposal", "probability": 60},
]


def make_pipeline(tenant_id: UUID, stages: list[dict] | None = None) -> UUID:
    pipeline_id = uuid4()
    _write(Pipeline(id=pipeline_id, tenant_id=tenant_id, name="Sales", stages=stages or DEFAULT_STAGES))
    return pipeline_id


def make_deal(tenant_id: UUID, pipeline_id: UUID, *, stage_key: str = "proposal", contact_id: UUID | None = None,
              company_id: UUID | None = None, stage_history: list | None = None,
              amount: Decimal | None = Decimal("2500.00")) -> UUID:
    deal_id = uuid4()
    entered = stage_history if stage_history is not None else [
        {"from": None, "to": stage_key, "probability": 60, "at": "2026-11-20T09:00:00", "by": "x"}
    ]
    _write(
        Deal(
            id=deal_id,
            tenant_id=tenant_id,
            pipeline_id=pipeline_id,
            contact_id=contact_id,
            company_id=company_id,
            title="Website rebuild",
            stage_key=stage_key,
            amount=amount,
            currency="GBP",
            probability=60,
            status="open",
            expected_close_date=datetime(2026, 12, 20).date(),
            stage_history=entered,
            created_at=datetime(2026, 11, 1, 9, 0),
        )
    )
    return deal_id


def make_activity(tenant_id: UUID, *, contact_id: UUID | None = None, deal_id: UUID | None = None,
                  kind: str = "note", subject: str | None = "Follow-up", body: str | None = "Wants a quote",
                  created_at: datetime | None = None) -> UUID:
    activity_id = uuid4()
    _write(
        Activity(
            id=activity_id,
            tenant_id=tenant_id,
            contact_id=contact_id,
            deal_id=deal_id,
            kind=kind,
            subject=subject,
            body=body,
            created_at=created_at or datetime(2026, 11, 25, 10, 0),
        )
    )
    return activity_id


def make_call(tenant_id: UUID, *, transcript: str | None = None, contact_id: UUID | None = None,
              summary: str | None = None, call_outcome: str | None = "booked",
              from_number: str = "+447700900123", to_number: str = "+442079460000") -> UUID:
    call_id = uuid4()
    _write(
        Call(
            id=call_id,
            tenant_id=tenant_id,
            contact_id=contact_id,
            direction="inbound",
            status="completed",
            from_number=from_number,
            to_number=to_number,
            started_at=datetime(2026, 11, 28, 14, 0),
            duration_seconds=95,
            transcript=transcript,
            summary=summary,
            call_outcome=call_outcome,
            intent="book",
        )
    )
    return call_id


def make_conversation(tenant_id: UUID, contact_id: UUID, *, channel: str = "sms",
                      messages: list[tuple[str, str]]) -> UUID:
    """messages are (direction, body) pairs, oldest first."""
    conversation_id = uuid4()
    base = datetime(2026, 11, 28, 9, 0)
    rows = [
        Message(
            id=uuid4(),
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            direction=direction,
            channel=channel,
            status="note" if direction == "note" else "received",
            body=body,
            created_at=base.replace(minute=index),
        )
        for index, (direction, body) in enumerate(messages)
    ]
    _write(
        Conversation(id=conversation_id, tenant_id=tenant_id, contact_id=contact_id, channel=channel),
        *rows,
    )
    return conversation_id
