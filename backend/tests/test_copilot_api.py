"""The copilot over HTTP: suggestions and drafts through the workspace's OpenAI connection, redacted and audited.

The OpenAI SDK runs for real. Its transport is replaced (see tests/copilot_support.py), so the tests can check
the exact request body that left the process.
"""

from __future__ import annotations

import json
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.models.models import AuditLog, Call, CopilotCall, CopilotTenantLimit
from app.services.clock import utc_now
from sqlalchemy.orm import Session
from tests.copilot_support import (
    OPENAI_KEY,
    RecordingOpenAI,
    make_activity,
    make_call,
    make_company,
    make_contact,
    make_conversation,
    make_deal,
    make_lead,
    make_pipeline,
)
from tests.support import Seed, connect_provider, rows, sync_engine

NEXT_ACTIONS_REPLY = json.dumps(
    {
        "suggestions": [
            {
                "title": "Email [PERSON_1] the quote",
                "rationale": "[PERSON_1] asked by email at [EMAIL_1].",
                "channel": "email",
            },
            {"title": "Call [PERSON_1] on [PHONE_1]", "rationale": "The number was confirmed.", "channel": "call"},
        ]
    }
)


def _ai_connected(client: TestClient, owner: dict) -> None:
    connect_provider(client, owner, "openai", {"api_key": OPENAI_KEY})


def _post(client: TestClient, owner: dict, path: str, json_body=None):
    headers = Seed.headers(owner["access_token"])
    if json_body is None:
        return client.post(path, headers=headers)
    return client.post(path, json=json_body, headers=headers)


def _copilot_rows(tenant_id) -> list[CopilotCall]:
    return rows(CopilotCall, CopilotCall.tenant_id == tenant_id)


def _audit(tenant_id) -> list[AuditLog]:
    return rows(AuditLog, AuditLog.tenant_id == tenant_id, AuditLog.resource_type == "copilot")


# --- module gate -------------------------------------------------------------------


def test_the_copilot_is_not_found_while_its_module_is_off(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = seed.owner("acme-cp-gate")
    monkeypatch.setattr(settings, "COPILOT_MODULE_ENABLED", False)

    assert _post(client, owner, f"/api/v1/copilot/leads/{uuid4()}/next-actions").status_code == 404
    assert client.get("/api/v1/copilot/usage", headers=Seed.headers(owner["access_token"])).status_code == 404
    assert openai_api.bodies == []


# --- next actions for leads and deals ----------------------------------------------


def test_lead_suggestions_use_the_workspace_connection_and_never_send_raw_personal_data(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-lead")
    _ai_connected(client, owner)
    tenant_id = owner["tenant_id"]
    contact_id = make_contact(tenant_id)
    lead_id = make_lead(tenant_id, contact_id=contact_id)
    make_activity(tenant_id, contact_id=contact_id, subject="Quote", body="Call Ada on 07700 900123, ada@example.com prefers email.")
    openai_api.reply = NEXT_ACTIONS_REPLY

    response = _post(client, owner, f"/api/v1/copilot/leads/{lead_id}/next-actions")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ai_generated"] is True
    assert body["suggestions"][0] == {
        "title": "Email Ada the quote",
        "rationale": "Ada asked by email at ada@example.com.",
        "channel": "email",
    }
    assert body["suggestions"][1]["title"] == "Call Ada on +44 7700 900123"

    (request,) = openai_api.bodies
    assert request["model"] == settings.OPENAI_MODEL
    assert request["messages"][0]["role"] == "system"
    sent = openai_api.sent_text()
    for raw in ("ada@example.com", "Ada", "Lovelace", "7700 900123", "Analytical Engines"):
        assert raw not in sent, raw
    assert "[EMAIL_1]" in sent
    assert "custom" not in sent.lower() and "never sent" not in sent

    (attempt,) = _copilot_rows(tenant_id)
    assert attempt.status == "succeeded"
    assert attempt.feature == "next_actions"
    assert attempt.subject_type == "lead"
    assert attempt.redactions["EMAIL"] >= 1
    assert attempt.redactions["PERSON"] >= 1
    assert attempt.prompt_characters > 0 and attempt.output_characters > 0

    (audit,) = _audit(tenant_id)
    assert audit.action == "copilot.next_actions"
    assert audit.changes["status"] == "succeeded"
    assert "ada@example.com" not in json.dumps(audit.changes)


def test_a_lead_without_a_contact_or_calls_still_gets_suggestions(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-lead-bare")
    _ai_connected(client, owner)
    lead_id = make_lead(owner["tenant_id"], score_override=75, score_factors=[])
    openai_api.reply = json.dumps({"suggestions": [{"title": "Qualify", "rationale": "Score is high.", "channel": "task"}]})

    response = _post(client, owner, f"/api/v1/copilot/leads/{lead_id}/next-actions")

    assert response.status_code == 200, response.text
    assert response.json()["suggestions"] == [{"title": "Qualify", "rationale": "Score is high.", "channel": "task"}]
    assert "Score: 75 (rule factors: none)" in openai_api.user_prompt()
    assert "Recent activity: none recorded (no contact linked)." in openai_api.user_prompt()


def test_deal_suggestions_describe_the_stage_and_redact_the_company(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-deal")
    _ai_connected(client, owner)
    tenant_id = owner["tenant_id"]
    contact_id = make_contact(tenant_id)
    company_id = make_company(tenant_id, "Analytical Engines Ltd")
    pipeline_id = make_pipeline(tenant_id)
    deal_id = make_deal(tenant_id, pipeline_id, contact_id=contact_id, company_id=company_id)
    make_activity(tenant_id, deal_id=deal_id, subject="Proposal sent", body=None)
    openai_api.reply = json.dumps(
        {"suggestions": [{"title": "Chase [ORGANISATION_1] proposal", "rationale": "Sent two weeks ago.", "channel": "email"}]}
    )

    response = _post(client, owner, f"/api/v1/copilot/deals/{deal_id}/next-actions")

    assert response.status_code == 200, response.text
    assert response.json()["suggestions"][0]["title"] == "Chase Analytical Engines Ltd proposal"
    prompt = openai_api.user_prompt()
    assert "Stage: Proposal (days in this stage:" in prompt
    assert "Analytical Engines" not in prompt
    assert "Proposal sent" in prompt
    assert "- none" in prompt  # no open tasks
    (attempt,) = _copilot_rows(tenant_id)
    assert attempt.subject_type == "deal" and attempt.redactions["ORGANISATION"] >= 1


def test_a_deal_with_an_unknown_stage_and_no_stage_history_still_gets_suggestions(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-deal-odd")
    _ai_connected(client, owner)
    pipeline_id = make_pipeline(owner["tenant_id"])
    deal_id = make_deal(owner["tenant_id"], pipeline_id, stage_key="legacy", stage_history=[], amount=None)
    openai_api.reply = json.dumps({"suggestions": [{"title": "Review", "rationale": "Stage is legacy.", "channel": "none"}]})

    response = _post(client, owner, f"/api/v1/copilot/deals/{deal_id}/next-actions")

    assert response.status_code == 200, response.text
    prompt = openai_api.user_prompt()
    assert "Stage: legacy (days in this stage: unknown)" in prompt
    assert "Amount: not set" in prompt


def test_a_stage_timestamp_with_a_timezone_is_read_correctly(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-deal-tz")
    _ai_connected(client, owner)
    pipeline_id = make_pipeline(owner["tenant_id"])
    entered = (utc_now() - timedelta(days=3)).replace(microsecond=0).isoformat() + "+00:00"
    deal_id = make_deal(
        owner["tenant_id"],
        pipeline_id,
        stage_history=[{"from": None, "to": "proposal", "probability": 60, "at": entered, "by": "x"}],
    )
    openai_api.reply = json.dumps({"suggestions": [{"title": "Follow up", "rationale": "r", "channel": "call"}]})

    assert _post(client, owner, f"/api/v1/copilot/deals/{deal_id}/next-actions").status_code == 200
    assert "(days in this stage: 3)" in openai_api.user_prompt()


# --- call summaries ----------------------------------------------------------------


def test_a_call_summary_restores_names_and_keeps_the_stored_summary(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-call")
    _ai_connected(client, owner)
    tenant_id = owner["tenant_id"]
    contact_id = make_contact(tenant_id)
    call_id = make_call(
        tenant_id,
        contact_id=contact_id,
        transcript="Hi, this is Ada Lovelace on 07700 900123. I'd like a visit on Friday.",
        summary="Stored earlier.",
    )
    openai_api.reply = "[PERSON_1] [PERSON_2] wants a visit on Friday."

    response = _post(client, owner, f"/api/v1/copilot/calls/{call_id}/summary")

    assert response.status_code == 200, response.text
    assert response.json()["summary"] == "Ada Lovelace wants a visit on Friday."
    assert "07700 900123" not in openai_api.sent_text()
    assert "Ada Lovelace" not in openai_api.sent_text()
    (attempt,) = _copilot_rows(tenant_id)
    assert attempt.feature == "call_summary" and attempt.status == "succeeded" and attempt.channel is None
    (call,) = rows(Call, Call.id == call_id)
    assert call.summary == "Stored earlier."


def test_a_long_transcript_is_sent_from_its_end(client: TestClient, seed: Seed, openai_api: RecordingOpenAI) -> None:
    owner = seed.owner("acme-cp-call-long")
    _ai_connected(client, owner)
    call_id = make_call(owner["tenant_id"], transcript="early words " * 1000 + "THE-OUTCOME-IS-BOOKED")
    openai_api.reply = "Visit booked."

    assert _post(client, owner, f"/api/v1/copilot/calls/{call_id}/summary").status_code == 200
    assert "THE-OUTCOME-IS-BOOKED" in openai_api.user_prompt()
    assert len(openai_api.user_prompt()) < 9000


def test_a_call_without_a_transcript_is_refused_before_the_provider_is_contacted(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-call-empty")
    _ai_connected(client, owner)
    call_id = make_call(owner["tenant_id"], transcript=None)

    response = _post(client, owner, f"/api/v1/copilot/calls/{call_id}/summary")

    assert response.status_code == 422
    assert response.json()["detail"] == "This call has no transcript to summarize."
    assert openai_api.bodies == []
    assert _copilot_rows(owner["tenant_id"]) == []


def test_an_unknown_caller_is_described_as_unknown(client: TestClient, seed: Seed, openai_api: RecordingOpenAI) -> None:
    owner = seed.owner("acme-cp-call-anon")
    _ai_connected(client, owner)
    call_id = make_call(owner["tenant_id"], transcript="Can I book a table?", call_outcome=None)
    openai_api.reply = "The caller asked to book a table."

    assert _post(client, owner, f"/api/v1/copilot/calls/{call_id}/summary").status_code == 200
    prompt = openai_api.user_prompt()
    assert "Caller: unknown" in prompt and "Outcome: none" in prompt


# --- reply drafts ------------------------------------------------------------------


def test_an_sms_draft_is_written_from_the_thread_and_leaves_internal_notes_out(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-sms")
    _ai_connected(client, owner)
    tenant_id = owner["tenant_id"]
    contact_id = make_contact(tenant_id)
    conversation_id = make_conversation(
        tenant_id,
        contact_id,
        channel="sms",
        messages=[("inbound", "Can I come in Friday?"), ("note", "INTERNAL-ONLY-NOTE"), ("outbound", "Friday works.")],
    )
    openai_api.reply = json.dumps({"subject": "", "body": "Hi [PERSON_1], Friday at 10 is free."})

    response = _post(client, owner, f"/api/v1/copilot/conversations/{conversation_id}/reply-draft", {"instruction": "  offer 10am  "})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["channel"] == "sms"
    assert body["subject"] == ""
    assert body["body"] == "Hi Ada, Friday at 10 is free."
    assert body["ai_generated"] is True
    assert body["note"].startswith("Written by AI.")
    prompt = openai_api.user_prompt()
    assert "Can I come in Friday?" in prompt and "Friday works." in prompt
    assert "INTERNAL-ONLY-NOTE" not in prompt
    assert "Staff instruction: offer 10am" in prompt
    assert "Ada" not in openai_api.sent_text()
    (attempt,) = _copilot_rows(tenant_id)
    assert attempt.feature == "reply_draft" and attempt.channel == "sms"


def test_an_email_draft_has_a_subject_and_restores_the_contact_address(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-email")
    _ai_connected(client, owner)
    contact_id = make_contact(owner["tenant_id"])
    conversation_id = make_conversation(
        owner["tenant_id"], contact_id, channel="email", messages=[("inbound", "Send me the price list.")]
    )
    openai_api.reply = json.dumps({"subject": "Your price list", "body": "Hello [PERSON_1], it is attached. Reply to [EMAIL_1]."})

    response = _post(client, owner, f"/api/v1/copilot/conversations/{conversation_id}/reply-draft")

    assert response.status_code == 200, response.text
    assert response.json()["subject"] == "Your price list"
    assert response.json()["body"] == "Hello Ada, it is attached. Reply to ada@example.com."
    assert response.json()["channel"] == "email"
    assert "ada@example.com" not in openai_api.sent_text()


def test_a_draft_request_with_no_body_or_blank_instruction_is_accepted(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-sms-plain")
    _ai_connected(client, owner)
    conversation_id = make_conversation(
        owner["tenant_id"], make_contact(owner["tenant_id"]), channel="whatsapp", messages=[("inbound", "Hello?")]
    )
    openai_api.reply = json.dumps({"body": "Hello, how can we help?"})

    response = _post(client, owner, f"/api/v1/copilot/conversations/{conversation_id}/reply-draft")
    assert response.status_code == 200, response.text
    assert response.json()["channel"] == "whatsapp"
    assert "Staff instruction" not in openai_api.user_prompt()

    response = _post(client, owner, f"/api/v1/copilot/conversations/{conversation_id}/reply-draft", {"instruction": "   "})
    assert response.status_code == 200, response.text
    assert "Staff instruction" not in openai_api.user_prompt()


def test_a_conversation_with_only_internal_notes_has_nothing_to_reply_to(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-notes-only")
    _ai_connected(client, owner)
    conversation_id = make_conversation(
        owner["tenant_id"], make_contact(owner["tenant_id"]), channel="sms", messages=[("note", "Internal only")]
    )

    response = _post(client, owner, f"/api/v1/copilot/conversations/{conversation_id}/reply-draft")

    assert response.status_code == 422
    assert response.json()["detail"] == "This conversation has no messages to reply to."
    assert openai_api.bodies == []


# --- refusals and failures ---------------------------------------------------------


def test_without_an_openai_connection_nothing_is_sent_and_the_refusal_is_recorded(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-noconn")
    lead_id = make_lead(owner["tenant_id"])

    response = _post(client, owner, f"/api/v1/copilot/leads/{lead_id}/next-actions")

    assert response.status_code == 503
    assert "OpenAI is not connected" in response.json()["detail"]
    assert openai_api.bodies == []
    (attempt,) = _copilot_rows(owner["tenant_id"])
    assert attempt.status == "refused" and attempt.error_code == "provider_not_connected"
    (audit,) = _audit(owner["tenant_id"])
    assert audit.changes["status"] == "refused"


def test_a_provider_error_is_reported_generically_and_recorded_without_text(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-provider-down")
    _ai_connected(client, owner)
    lead_id = make_lead(owner["tenant_id"])
    openai_api.status = 500

    response = _post(client, owner, f"/api/v1/copilot/leads/{lead_id}/next-actions")

    assert response.status_code == 502
    assert response.json()["detail"] == "The AI provider did not return a result. Try again later."
    (attempt,) = _copilot_rows(owner["tenant_id"])
    assert attempt.status == "failed" and attempt.error_code == "provider_error" and attempt.model == settings.OPENAI_MODEL
    assert "upstream" not in json.dumps(_audit(owner["tenant_id"])[0].changes)


def test_an_unusable_reply_is_refused_and_recorded_as_invalid_output(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-bad-reply")
    _ai_connected(client, owner)
    lead_id = make_lead(owner["tenant_id"])
    openai_api.reply = "Sure, here are some ideas!"

    response = _post(client, owner, f"/api/v1/copilot/leads/{lead_id}/next-actions")

    assert response.status_code == 502
    assert response.json()["detail"] == "The reply was not valid JSON. Try again."
    (attempt,) = _copilot_rows(owner["tenant_id"])
    assert attempt.status == "failed" and attempt.error_code == "invalid_output"
    assert attempt.output_characters == len("Sure, here are some ideas!")


def test_a_saved_credential_that_cannot_be_read_is_a_failed_attempt_not_a_crash(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import copilot_service

    owner = seed.owner("acme-cp-bad-key")
    lead_id = make_lead(owner["tenant_id"])

    async def broken(db, tenant_id):
        raise RuntimeError("stored credential cannot be decrypted")

    monkeypatch.setattr(copilot_service, "optional_ai_service", broken)

    response = _post(client, owner, f"/api/v1/copilot/leads/{lead_id}/next-actions")

    assert response.status_code == 502
    (attempt,) = _copilot_rows(owner["tenant_id"])
    assert attempt.status == "failed" and attempt.error_code == "provider_unavailable"


# --- daily limits ------------------------------------------------------------------


def test_the_workspace_limit_stops_the_call_before_the_provider_and_refused_calls_do_not_count(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-limit")
    _ai_connected(client, owner)
    headers = Seed.headers(owner["access_token"])
    lead_id = make_lead(owner["tenant_id"])
    assert client.put("/api/v1/copilot/limit", json={"daily_limit": 1}, headers=headers).status_code == 200
    openai_api.reply = json.dumps({"suggestions": [{"title": "Call", "rationale": "r", "channel": "call"}]})

    assert _post(client, owner, f"/api/v1/copilot/leads/{lead_id}/next-actions").status_code == 200
    blocked = _post(client, owner, f"/api/v1/copilot/leads/{lead_id}/next-actions")

    assert blocked.status_code == 429
    assert "daily limit of 1" in blocked.json()["detail"]
    assert len(openai_api.bodies) == 1
    statuses = sorted((row.status, row.error_code) for row in _copilot_rows(owner["tenant_id"]))
    assert statuses == [("refused", "limit_reached"), ("succeeded", None)]

    usage = client.get("/api/v1/copilot/usage", headers=headers).json()
    assert usage == {
        "daily_limit": 1,
        "default_limit": settings.COPILOT_DAILY_LIMIT_PER_TENANT,
        "override": True,
        "used_last_24h": 1,
        "remaining": 0,
    }


def test_a_limit_of_zero_switches_copilot_calls_off_for_the_workspace(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-zero")
    _ai_connected(client, owner)
    lead_id = make_lead(owner["tenant_id"])
    client.put("/api/v1/copilot/limit", json={"daily_limit": 0}, headers=Seed.headers(owner["access_token"]))

    response = _post(client, owner, f"/api/v1/copilot/leads/{lead_id}/next-actions")

    assert response.status_code == 429
    assert openai_api.bodies == []


def test_without_an_override_the_platform_default_applies(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-cp-default")

    usage = client.get("/api/v1/copilot/usage", headers=Seed.headers(owner["access_token"])).json()

    assert usage["daily_limit"] == settings.COPILOT_DAILY_LIMIT_PER_TENANT
    assert usage["override"] is False and usage["used_last_24h"] == 0


def test_attempts_older_than_a_day_do_not_count_and_abandoned_reservations_are_closed(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = seed.owner("acme-cp-window")
    _ai_connected(client, owner)
    tenant_id = owner["tenant_id"]
    lead_id = make_lead(tenant_id)
    monkeypatch.setattr(settings, "COPILOT_DAILY_LIMIT_PER_TENANT", 2)
    now = utc_now()
    with Session(sync_engine) as session:
        session.add_all(
            [
                CopilotCall(id=uuid4(), tenant_id=tenant_id, feature="next_actions", subject_type="lead", status="succeeded", created_at=now - timedelta(hours=25)),
                CopilotCall(id=uuid4(), tenant_id=tenant_id, feature="next_actions", subject_type="lead", status="pending", created_at=now - timedelta(minutes=30)),
            ]
        )
        session.commit()
    openai_api.reply = json.dumps({"suggestions": [{"title": "Call", "rationale": "r", "channel": "call"}]})

    assert _post(client, owner, f"/api/v1/copilot/leads/{lead_id}/next-actions").status_code == 200

    abandoned = [row for row in _copilot_rows(tenant_id) if row.created_at < now - timedelta(minutes=10)]
    assert {row.status for row in abandoned} == {"succeeded", "failed"}
    interrupted = [row for row in abandoned if row.status == "failed"]
    assert interrupted and interrupted[0].error_code == "interrupted"
    usage = client.get("/api/v1/copilot/usage", headers=Seed.headers(owner["access_token"])).json()
    assert usage["used_last_24h"] == 2  # the interrupted row and the new success


def test_owners_and_managers_can_change_the_limit_and_only_within_range(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-cp-limit-roles")
    headers = Seed.headers(owner["access_token"])
    manager = seed.login(seed.member(owner["tenant_id"], "manager", "acme-cp-limit-roles"))
    receptionist = seed.login(seed.member(owner["tenant_id"], "receptionist", "acme-cp-limit-roles"))

    assert client.put("/api/v1/copilot/limit", json={"daily_limit": 5000}, headers=Seed.headers(manager)).json()["daily_limit"] == 5000
    assert client.put("/api/v1/copilot/limit", json={"daily_limit": 10001}, headers=headers).status_code == 422
    assert client.put("/api/v1/copilot/limit", json={"daily_limit": -1}, headers=headers).status_code == 422
    assert client.put("/api/v1/copilot/limit", json={"daily_limit": 3, "extra": True}, headers=headers).status_code == 422
    assert client.put("/api/v1/copilot/limit", json={"daily_limit": 3}, headers=Seed.headers(receptionist)).status_code == 403

    (row,) = rows(CopilotTenantLimit, CopilotTenantLimit.tenant_id == owner["tenant_id"])
    assert row.daily_limit == 5000


# --- roles and isolation -----------------------------------------------------------


def test_viewers_cannot_run_copilot_actions_and_write_roles_can(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-roles")
    _ai_connected(client, owner)
    lead_id = make_lead(owner["tenant_id"])
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-cp-roles"))
    sales = seed.login(seed.member(owner["tenant_id"], "sales", "acme-cp-roles"))
    openai_api.reply = json.dumps({"suggestions": [{"title": "Call", "rationale": "r", "channel": "call"}]})

    assert client.post(f"/api/v1/copilot/leads/{lead_id}/next-actions", headers=Seed.headers(viewer)).status_code == 403
    assert client.get("/api/v1/copilot/usage", headers=Seed.headers(viewer)).status_code == 403
    assert client.get("/api/v1/copilot/history", headers=Seed.headers(viewer)).status_code == 403
    assert openai_api.bodies == []

    assert client.post(f"/api/v1/copilot/leads/{lead_id}/next-actions", headers=Seed.headers(sales)).status_code == 200


def test_another_workspaces_records_are_not_found_and_nothing_is_recorded(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-iso-a")
    _ai_connected(client, owner)
    other = seed.owner("acme-cp-iso-b")
    _ai_connected(client, other)
    foreign_lead = make_lead(other["tenant_id"])
    foreign_call = make_call(other["tenant_id"], transcript="private words")

    assert _post(client, owner, f"/api/v1/copilot/leads/{foreign_lead}/next-actions").status_code == 404
    assert _post(client, owner, f"/api/v1/copilot/calls/{foreign_call}/summary").status_code == 404
    assert _post(client, owner, f"/api/v1/copilot/deals/{uuid4()}/next-actions").status_code == 404
    assert _post(client, owner, f"/api/v1/copilot/conversations/{uuid4()}/reply-draft").status_code == 404
    assert openai_api.bodies == []
    assert _copilot_rows(owner["tenant_id"]) == []


def test_history_lists_attempts_for_owners_and_managers_without_any_text(
    client: TestClient, seed: Seed, openai_api: RecordingOpenAI
) -> None:
    owner = seed.owner("acme-cp-history")
    _ai_connected(client, owner)
    headers = Seed.headers(owner["access_token"])
    lead_id = make_lead(owner["tenant_id"])
    openai_api.reply = json.dumps({"suggestions": [{"title": "Call Ada", "rationale": "Ada asked.", "channel": "call"}]})
    _post(client, owner, f"/api/v1/copilot/leads/{lead_id}/next-actions")

    response = client.get("/api/v1/copilot/history", params={"page": 1, "page_size": 5}, headers=headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1 and body["page"] == 1 and body["page_size"] == 5
    (item,) = body["items"]
    assert item["status"] == "succeeded" and item["feature"] == "next_actions" and item["subject_id"] == str(lead_id)
    assert item["redactions"]["PERSON"] >= 1
    assert "Ada" not in json.dumps(body) and "ada@example.com" not in json.dumps(body)
    assert client.get("/api/v1/copilot/history", params={"page_size": 0}, headers=headers).status_code == 422
