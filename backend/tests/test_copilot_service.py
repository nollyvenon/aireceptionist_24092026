"""The copilot service and its error mapping, exercised directly where HTTP would hide the branch."""

from __future__ import annotations

import json
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.v1.copilot import _http_error
from app.config import settings
from app.models.models import CopilotCall, CopilotTenantLimit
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
from tests.copilot_support import make_call, make_contact, make_conversation, make_lead
from tests.support import Seed, rows, run_db


class ScriptedAI:
    """A workspace AI service that answers with a fixed reply and records every prompt it was given."""

    model = "scripted-model"

    def __init__(self, reply: str | None = None, error: Exception | None = None) -> None:
        self.reply = reply
        self.error = error
        self.prompts: list[tuple[str, str]] = []

    def generate_response(self, messages, system_prompt, temperature, max_tokens) -> str | None:
        self.prompts.append((system_prompt, messages[-1]["content"]))
        if self.error is not None:
            raise self.error
        return self.reply


def _use_ai(monkeypatch: pytest.MonkeyPatch, ai: ScriptedAI | None) -> None:
    async def connected(db, tenant_id):
        return ai

    monkeypatch.setattr(copilot_service, "optional_ai_service", connected)


def _actor(owner: dict) -> Actor:
    return Actor(user_id=owner["user_id"], ip_address="203.0.113.7", user_agent="pytest")


def test_every_copilot_error_maps_to_its_http_status() -> None:
    expected = {
        CopilotNotFound: 404,
        CopilotNothingToSend: 422,
        CopilotLimitReached: 429,
        CopilotUnavailable: 503,
        CopilotProviderError: 502,
    }
    for error_type, status in expected.items():
        error = error_type("message")
        exc = _http_error(error)
        assert isinstance(exc, HTTPException)
        assert exc.status_code == status
        assert exc.detail == str(error)


def test_an_unmapped_copilot_error_is_an_internal_error_with_no_detail() -> None:
    exc = _http_error(CopilotError("should not reach staff"))

    assert exc.status_code == 500
    assert exc.detail == "Internal server error"


def test_the_limit_message_names_the_limit() -> None:
    error = CopilotLimitReached(7)

    assert error.daily_limit == 7
    assert "daily limit of 7 calls" in str(error)


def test_an_out_of_range_limit_is_refused_by_the_service(seed: Seed) -> None:
    owner = seed.owner("acme-copilot-range")

    with pytest.raises(ValueError, match="out of range"):
        run_db(lambda db: copilot_service.set_daily_limit(db, tenant_id=owner["tenant_id"], actor=_actor(owner), daily_limit=10001))
    assert rows(CopilotTenantLimit, CopilotTenantLimit.tenant_id == owner["tenant_id"]) == []


def test_the_service_drafts_a_reply_through_whatever_ai_service_the_workspace_has(
    seed: Seed, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = seed.owner("acme-copilot-direct")
    contact_id = make_contact(owner["tenant_id"], first_name="Grace", last_name=None, email=None, phone=None)
    conversation_id = make_conversation(owner["tenant_id"], contact_id, channel="email", messages=[("inbound", "Hi there")])
    ai = ScriptedAI(reply=json.dumps({"subject": "Re: hi", "body": "Hello [PERSON_1]."}))
    _use_ai(monkeypatch, ai)

    draft = run_db(
        lambda db: copilot_service.draft_reply(
            db, tenant_id=owner["tenant_id"], actor=_actor(owner), conversation_id=conversation_id, instruction=None
        )
    )

    assert draft == {"channel": "email", "subject": "Re: hi", "body": "Hello Grace."}
    ((system_prompt, user_message),) = ai.prompts
    assert "one reply to a customer" in system_prompt
    assert "Grace" not in user_message
    (attempt,) = rows(CopilotCall, CopilotCall.tenant_id == owner["tenant_id"])
    assert attempt.status == "succeeded" and attempt.model == "scripted-model"


def test_a_failing_workspace_ai_service_settles_the_attempt_as_failed(
    seed: Seed, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = seed.owner("acme-copilot-fail")
    call_id = make_call(owner["tenant_id"], transcript="I need a visit.")
    _use_ai(monkeypatch, ScriptedAI(error=ConnectionError("network down")))

    with pytest.raises(CopilotProviderError, match="did not return a result"):
        run_db(lambda db: copilot_service.summarize_call(db, tenant_id=owner["tenant_id"], actor=_actor(owner), call_id=call_id))

    (attempt,) = rows(CopilotCall, CopilotCall.tenant_id == owner["tenant_id"])
    assert attempt.status == "failed" and attempt.error_code == "provider_error"
    assert attempt.model == "scripted-model"
    assert attempt.output_characters == 0


def test_an_empty_summary_from_the_provider_is_an_invalid_output(seed: Seed, monkeypatch: pytest.MonkeyPatch) -> None:
    owner = seed.owner("acme-copilot-empty")
    call_id = make_call(owner["tenant_id"], transcript="Thanks, bye.")
    _use_ai(monkeypatch, ScriptedAI(reply="   "))

    with pytest.raises(CopilotProviderError, match="was empty"):
        run_db(lambda db: copilot_service.summarize_call(db, tenant_id=owner["tenant_id"], actor=_actor(owner), call_id=call_id))

    (attempt,) = rows(CopilotCall, CopilotCall.tenant_id == owner["tenant_id"])
    assert attempt.status == "failed" and attempt.error_code == "invalid_output"


def test_a_missing_connection_is_refused_by_the_service(seed: Seed, monkeypatch: pytest.MonkeyPatch) -> None:
    owner = seed.owner("acme-copilot-none")
    lead_id = make_lead(owner["tenant_id"])
    _use_ai(monkeypatch, None)

    with pytest.raises(CopilotUnavailable, match="OpenAI is not connected"):
        run_db(
            lambda db: copilot_service.suggest_next_actions(
                db, tenant_id=owner["tenant_id"], actor=_actor(owner), subject_type="lead", subject_id=lead_id
            )
        )
    (attempt,) = rows(CopilotCall, CopilotCall.tenant_id == owner["tenant_id"])
    assert attempt.status == "refused"


def test_a_workspace_that_disabled_copilot_is_refused_by_the_service(seed: Seed, monkeypatch: pytest.MonkeyPatch) -> None:
    owner = seed.owner("acme-copilot-disabled")
    call_id = make_call(owner["tenant_id"], transcript="Hello.")
    ai = ScriptedAI(reply="Hi.")
    _use_ai(monkeypatch, ai)
    run_db(lambda db: copilot_service.set_daily_limit(db, tenant_id=owner["tenant_id"], actor=_actor(owner), daily_limit=0))

    with pytest.raises(CopilotLimitReached):
        run_db(lambda db: copilot_service.summarize_call(db, tenant_id=owner["tenant_id"], actor=_actor(owner), call_id=call_id))
    assert ai.prompts == []


def test_a_missing_call_or_conversation_is_not_found(seed: Seed, monkeypatch: pytest.MonkeyPatch) -> None:
    owner = seed.owner("acme-copilot-missing")
    _use_ai(monkeypatch, ScriptedAI(reply="x"))

    with pytest.raises(CopilotNotFound, match="Call not found"):
        run_db(lambda db: copilot_service.summarize_call(db, tenant_id=owner["tenant_id"], actor=_actor(owner), call_id=uuid4()))
    with pytest.raises(CopilotNotFound, match="Conversation not found"):
        run_db(
            lambda db: copilot_service.draft_reply(
                db, tenant_id=owner["tenant_id"], actor=_actor(owner), conversation_id=uuid4(), instruction=None
            )
        )
    assert rows(CopilotCall, CopilotCall.tenant_id == owner["tenant_id"]) == []


def test_a_reply_draft_for_a_thread_with_no_messages_is_refused(seed: Seed, monkeypatch: pytest.MonkeyPatch) -> None:
    owner = seed.owner("acme-copilot-thread")
    conversation_id = make_conversation(owner["tenant_id"], make_contact(owner["tenant_id"]), messages=[])
    _use_ai(monkeypatch, ScriptedAI(reply="{}"))

    with pytest.raises(CopilotNothingToSend, match="no messages"):
        run_db(
            lambda db: copilot_service.draft_reply(
                db, tenant_id=owner["tenant_id"], actor=_actor(owner), conversation_id=conversation_id, instruction=None
            )
        )


def test_usage_reports_the_default_limit_and_the_window_count(seed: Seed, monkeypatch: pytest.MonkeyPatch) -> None:
    owner = seed.owner("acme-copilot-usage")

    usage = run_db(lambda db: copilot_service.usage(db, tenant_id=owner["tenant_id"]))

    assert usage.daily_limit == settings.COPILOT_DAILY_LIMIT_PER_TENANT
    assert usage.override is False
    assert usage.remaining == settings.COPILOT_DAILY_LIMIT_PER_TENANT
