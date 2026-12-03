"""Campaign tools: UTM links, conversion goals, the campaign calendar and AI drafts.

The AI tests use a recorded fake provider. No test sends to OpenAI, and a draft is never saved or sent.
"""

from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.models.models import AuditLog
from app.services import ai_drafts, messaging
from app.services.clock import utc_now
from app.services.tracking import TrackingError, build_tracked_url, validate_target_url
from tests.support import Seed, rows, run_db
from tests.test_campaigns_api import _campaign, _contact, _run_jobs
from tests.test_messaging_api import _grant, _h, _inbound

LINK = "https://shop.example.com/spring?ref=vip#offer"


# ---------- UTM builder (unit) ----------


def test_a_blank_destination_has_no_tracked_link() -> None:
    assert build_tracked_url(None, {"utm_source": "sms"}) is None
    assert build_tracked_url("   ", {"utm_source": "sms"}) is None


def test_only_absolute_http_links_can_be_tracked() -> None:
    for bad in ("ftp://files.example.com/a", "javascript:alert(1)", "shop.example.com/offer", "https://"):
        with pytest.raises(TrackingError):
            validate_target_url(bad)


def test_utm_parameters_are_appended_and_the_rest_of_the_link_is_kept() -> None:
    tracked = build_tracked_url(LINK, {"utm_source": "voicedesk", "utm_campaign": " spring ", "utm_medium": None})

    parts = urlsplit(tracked)
    query = parse_qs(parts.query)
    assert (parts.scheme, parts.netloc, parts.path, parts.fragment) == ("https", "shop.example.com", "/spring", "offer")
    assert query == {"ref": ["vip"], "utm_source": ["voicedesk"], "utm_campaign": ["spring"]}


def test_an_existing_utm_parameter_is_replaced_not_duplicated() -> None:
    tracked = build_tracked_url("https://shop.example.com/?utm_source=old&a=1", {"utm_source": "new", "utm_medium": "sms"})

    query = parse_qs(urlsplit(tracked).query)
    assert query == {"a": ["1"], "utm_source": ["new"], "utm_medium": ["sms"]}


def test_blank_utm_values_are_left_out() -> None:
    tracked = build_tracked_url("https://shop.example.com/", {"utm_source": "   ", "utm_content": ""})

    assert tracked == "https://shop.example.com/"


# ---------- Tracking and goals (API) ----------


def test_a_campaign_returns_its_tracked_link_and_utm_values(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-track")
    headers = _h(owner["access_token"])

    created = _campaign(
        client,
        headers,
        target_url=LINK,
        utm_source="voicedesk",
        utm_medium="",
        utm_campaign="Spring Offer",
    )

    assert created["target_url"] == LINK
    assert created["utm"] == {"utm_source": "voicedesk", "utm_campaign": "Spring Offer"}
    tracked = parse_qs(urlsplit(created["tracked_url"]).query)
    assert tracked["utm_campaign"] == ["Spring Offer"]
    assert created["goal"] is None


def test_a_campaign_without_a_link_has_no_tracked_link(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-track-none")

    created = _campaign(client, _h(owner["access_token"]))

    assert created["tracked_url"] is None
    assert created["utm"] == {}


def test_an_invalid_destination_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-track-bad")

    response = client.post(
        "/api/v1/campaigns",
        json={"name": "Bad", "channel": "sms", "body": "Hi", "target_url": "javascript:alert(1)"},
        headers=_h(owner["access_token"]),
    )

    assert response.status_code == 422


def test_a_goal_needs_both_a_type_and_a_target(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-goal-pair")
    headers = _h(owner["access_token"])

    type_only = client.post(
        "/api/v1/campaigns",
        json={"name": "A", "channel": "sms", "body": "Hi", "goal_type": "reply"},
        headers=headers,
    )
    target_only = client.post(
        "/api/v1/campaigns",
        json={"name": "B", "channel": "sms", "body": "Hi", "goal_target": 5},
        headers=headers,
    )

    assert type_only.status_code == 422
    assert target_only.status_code == 422


def test_an_unknown_goal_type_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-goal-unknown")

    response = client.post(
        "/api/v1/campaigns",
        json={"name": "A", "channel": "sms", "body": "Hi", "goal_type": "sale", "goal_target": 5},
        headers=_h(owner["access_token"]),
    )

    assert response.status_code == 422


def test_a_draft_goal_shows_no_progress_until_the_campaign_starts(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-goal-draft")
    headers = _h(owner["access_token"])

    created = _campaign(client, headers, goal_type="reply", goal_target=2)

    assert created["goal"] == {"type": "reply", "target": 2, "achieved": 0, "met": False}


def test_a_patch_can_change_the_link_and_clear_the_goal(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-patch-track")
    headers = _h(owner["access_token"])
    campaign = _campaign(client, headers, goal_type="reply", goal_target=3)

    changed = client.patch(
        f"/api/v1/campaigns/{campaign['id']}",
        json={"target_url": "https://shop.example.com/x", "utm_source": "  ", "goal_type": None, "goal_target": None},
        headers=headers,
    )

    assert changed.status_code == 200, changed.text
    assert changed.json()["tracked_url"] == "https://shop.example.com/x"
    assert changed.json()["goal"] is None
    assert changed.json()["utm"] == {}


def test_a_patch_that_leaves_a_goal_half_set_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-patch-half")
    headers = _h(owner["access_token"])
    campaign = _campaign(client, headers)

    response = client.patch(
        f"/api/v1/campaigns/{campaign['id']}", json={"goal_type": "appointment"}, headers=headers
    )

    assert response.status_code == 422


def test_a_patch_with_an_invalid_link_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-patch-link")
    headers = _h(owner["access_token"])
    campaign = _campaign(client, headers)

    response = client.patch(
        f"/api/v1/campaigns/{campaign['id']}", json={"target_url": "not a link"}, headers=headers
    )

    assert response.status_code == 422


def test_reply_goal_counts_distinct_recipients_who_replied_after_the_send(client: TestClient, seed: Seed, channel) -> None:
    owner = seed.owner("acme-goal-reply")
    headers = _h(owner["access_token"])
    seed.phone_number(owner["tenant_id"], "+15550100")
    first = _contact(client, headers, "Ada", phone="+15550201", tags=["vip"])
    second = _contact(client, headers, "Bola", phone="+15550202", tags=["vip"])
    _contact(client, headers, "Chidi", phone="+15550203", tags=["other"])
    for contact_id in (first, second):
        _grant(client, headers, contact_id)
    campaign = _campaign(client, headers, goal_type="reply", goal_target=2)
    client.post(f"/api/v1/campaigns/{campaign['id']}/schedule", json={}, headers=headers)
    _run_jobs()
    tenant = owner["tenant_id"]

    _inbound(seed, tenant, "+15550201", "Yes please", "SMreply1")
    _inbound(seed, tenant, "+15550201", "Still interested", "SMreply2")
    _inbound(seed, tenant, "+15550203", "Not on this list", "SMreply3")
    after_one = client.get(f"/api/v1/campaigns/{campaign['id']}", headers=headers).json()["goal"]
    _inbound(seed, tenant, "+15550202", "Tell me more", "SMreply4")
    after_two = client.get(f"/api/v1/campaigns/{campaign['id']}", headers=headers).json()["goal"]

    assert after_one == {"type": "reply", "target": 2, "achieved": 1, "met": False}
    assert after_two == {"type": "reply", "target": 2, "achieved": 2, "met": True}


def test_reply_goal_ignores_replies_on_another_channel(client: TestClient, seed: Seed, channel) -> None:
    owner = seed.owner("acme-goal-channel")
    headers = _h(owner["access_token"])
    seed.phone_number(owner["tenant_id"], "+15550100")
    contact = _contact(client, headers, "Ada", phone="+15550211", tags=["vip"])
    _grant(client, headers, contact)
    campaign = _campaign(client, headers, goal_type="reply", goal_target=1)
    client.post(f"/api/v1/campaigns/{campaign['id']}/schedule", json={}, headers=headers)
    _run_jobs()

    async def whatsapp_reply(db):
        await messaging.record_inbound_sms(
            db,
            tenant_id=owner["tenant_id"],
            raw_from="+15550211",
            body="ok",
            provider_message_id="WAreply1",
            moment=utc_now(),
            channel="whatsapp",
        )
        await db.commit()

    run_db(whatsapp_reply)

    goal = client.get(f"/api/v1/campaigns/{campaign['id']}", headers=headers).json()["goal"]
    assert goal["achieved"] == 0


def test_appointment_goal_counts_recipients_who_booked_after_the_send(client: TestClient, seed: Seed, channel) -> None:
    owner = seed.owner("acme-goal-appt")
    headers = _h(owner["access_token"])
    seed.phone_number(owner["tenant_id"], "+15550100")
    booked = _contact(client, headers, "Ada", phone="+15550221", tags=["vip"])
    _contact(client, headers, "Bola", phone="+15550222", tags=["vip"])
    _grant(client, headers, booked)
    campaign = _campaign(client, headers, goal_type="appointment", goal_target=1)
    client.post(f"/api/v1/campaigns/{campaign['id']}/schedule", json={}, headers=headers)
    _run_jobs()
    seed.appointment(owner["tenant_id"], booked)

    goal = client.get(f"/api/v1/campaigns/{campaign['id']}", headers=headers).json()["goal"]

    assert goal == {"type": "appointment", "target": 1, "achieved": 1, "met": True}


# ---------- Calendar (API) ----------


def test_the_calendar_lists_scheduled_campaigns_in_time_order_inside_the_range(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-calendar")
    headers = _h(owner["access_token"])
    _contact(client, headers, "Ada", phone="+15550231", tags=["vip"])
    later = _campaign(client, headers, name="Later")
    earlier = _campaign(client, headers, name="Earlier")
    _campaign(client, headers, name="Never scheduled")
    client.post(
        f"/api/v1/campaigns/{later['id']}/schedule",
        json={"scheduled_at": "2031-01-12T14:30:00+01:00"},
        headers=headers,
    )
    client.post(
        f"/api/v1/campaigns/{earlier['id']}/schedule",
        json={"scheduled_at": "2031-01-10T09:00:00Z"},
        headers=headers,
    )

    response = client.get(
        "/api/v1/campaigns/calendar", params={"start": "2031-01-10", "end": "2031-01-12"}, headers=headers
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert [item["name"] for item in body["items"]] == ["Earlier", "Later"]
    assert body["items"][1]["when"].startswith("2031-01-12T13:30:00")
    assert body["start"] == "2031-01-10" and body["end"] == "2031-01-12"


def test_the_calendar_excludes_days_outside_the_range(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-calendar-out")
    headers = _h(owner["access_token"])
    _contact(client, headers, "Ada", phone="+15550241", tags=["vip"])
    campaign = _campaign(client, headers)
    client.post(
        f"/api/v1/campaigns/{campaign['id']}/schedule",
        json={"scheduled_at": "2031-03-05T08:00:00Z"},
        headers=headers,
    )

    response = client.get(
        "/api/v1/campaigns/calendar", params={"start": "2031-03-06", "end": "2031-03-10"}, headers=headers
    )

    assert response.json()["items"] == []


def test_the_calendar_rejects_a_backwards_or_oversized_range(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-calendar-range")
    headers = _h(owner["access_token"])

    backwards = client.get(
        "/api/v1/campaigns/calendar", params={"start": "2031-01-10", "end": "2031-01-09"}, headers=headers
    )
    oversized = client.get(
        "/api/v1/campaigns/calendar", params={"start": "2031-01-01", "end": "2031-12-31"}, headers=headers
    )

    assert backwards.status_code == 422
    assert oversized.status_code == 422


def test_the_calendar_needs_both_dates(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-calendar-missing")

    response = client.get(
        "/api/v1/campaigns/calendar", params={"start": "2031-01-10"}, headers=_h(owner["access_token"])
    )

    assert response.status_code == 422


# ---------- AI drafts (API) ----------


class FakeAI:
    def __init__(self, reply: str | None = None, error: Exception | None = None) -> None:
        self.reply = reply
        self.error = error
        self.calls: list = []

    def generate_response(self, messages, system_prompt, temperature=0.7, max_tokens=2000) -> str:
        self.calls.append((messages, system_prompt))
        if self.error is not None:
            raise self.error
        return self.reply


def _use_ai(monkeypatch, fake: FakeAI) -> None:
    async def build(db, tenant_id):
        return fake

    monkeypatch.setattr(ai_drafts, "build_ai_service", build)


def _draft(client: TestClient, headers: dict, channel: str = "sms", brief: str = "Spring sale on facials"):
    return client.post("/api/v1/campaigns/drafts", json={"brief": brief, "channel": channel}, headers=headers)


def test_ai_drafts_are_switched_off_by_default(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-draft-off")
    fake = FakeAI(reply='{"subject": "", "body": "Hi"}')
    _use_ai(monkeypatch, fake)
    monkeypatch.setattr(settings, "AI_FEATURES_ENABLED", False)

    response = _draft(client, _h(owner["access_token"]))

    assert response.status_code == 503
    assert "switched off" in response.json()["detail"]
    assert fake.calls == []


def test_ai_drafts_need_the_workspace_to_connect_openai(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-draft-noai")
    monkeypatch.setattr(settings, "AI_FEATURES_ENABLED", True)

    response = _draft(client, _h(owner["access_token"]))

    assert response.status_code == 503
    assert "OpenAI is not connected" in response.json()["detail"]


def test_a_text_draft_is_returned_flagged_as_ai_written_and_saved_nowhere(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-draft-sms")
    fake = FakeAI(reply='{"subject": "", "body": "Facials 10% off this week. Reply STOP to opt out."}')
    _use_ai(monkeypatch, fake)
    monkeypatch.setattr(settings, "AI_FEATURES_ENABLED", True)

    response = _draft(client, _h(owner["access_token"]))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ai_generated"] is True
    assert body["body"].startswith("Facials 10% off")
    assert body["subject"] == ""
    assert "Review and edit" in body["note"]
    assert client.get("/api/v1/campaigns", headers=_h(owner["access_token"])).json()["total"] == 0
    assert rows(AuditLog, AuditLog.action == "campaign.ai_draft", AuditLog.tenant_id == owner["tenant_id"])
    assert "Channel: sms" in fake.calls[0][0][0]["content"]


def test_an_email_draft_keeps_its_subject_and_accepts_a_fenced_reply(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-draft-email")
    fake = FakeAI(reply='```json\n{"subject": "Your spring glow", "body": "Book a facial."}\n```')
    _use_ai(monkeypatch, fake)
    monkeypatch.setattr(settings, "AI_FEATURES_ENABLED", True)

    response = _draft(client, _h(owner["access_token"]), channel="email")

    assert response.status_code == 200, response.text
    assert response.json()["subject"] == "Your spring glow"
    assert response.json()["body"] == "Book a facial."


def test_a_provider_failure_becomes_a_bad_gateway_without_leaking_detail(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-draft-fail")
    _use_ai(monkeypatch, FakeAI(error=RuntimeError("secret upstream text")))
    monkeypatch.setattr(settings, "AI_FEATURES_ENABLED", True)

    response = _draft(client, _h(owner["access_token"]))

    assert response.status_code == 502
    assert "secret upstream" not in response.text


@pytest.mark.parametrize(
    "index, reply",
    [
        (0, "Sorry, I cannot help with that."),
        (1, "[1, 2]"),
        (2, '{"subject": "", "body": "   "}'),
        (3, '{"subject": "", "body": 7}'),
    ],
)
def test_a_draft_that_is_not_usable_text_is_refused(client: TestClient, seed: Seed, monkeypatch, index: int, reply: str) -> None:
    owner = seed.owner(f"acme-draft-shape-{index}")
    _use_ai(monkeypatch, FakeAI(reply=reply))
    monkeypatch.setattr(settings, "AI_FEATURES_ENABLED", True)

    response = _draft(client, _h(owner["access_token"]))

    assert response.status_code == 502


def test_an_email_draft_without_a_subject_is_refused(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-draft-nosubject")
    _use_ai(monkeypatch, FakeAI(reply='{"subject": "", "body": "Hello"}'))
    monkeypatch.setattr(settings, "AI_FEATURES_ENABLED", True)

    response = _draft(client, _h(owner["access_token"]), channel="email")

    assert response.status_code == 502


def test_a_draft_too_long_for_a_text_is_refused(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-draft-long")
    long_body = "x" * (ai_drafts.MAX_TEXT_CHARACTERS_SMS + 1)
    _use_ai(monkeypatch, FakeAI(reply=f'{{"subject": "", "body": "{long_body}"}}'))
    monkeypatch.setattr(settings, "AI_FEATURES_ENABLED", True)

    response = _draft(client, _h(owner["access_token"]))

    assert response.status_code == 502


def test_a_draft_over_the_email_length_is_refused(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-draft-long-email")
    long_body = "x" * (ai_drafts.MAX_BODY_CHARACTERS_EMAIL + 1)
    _use_ai(monkeypatch, FakeAI(reply=f'{{"subject": "Hi", "body": "{long_body}"}}'))
    monkeypatch.setattr(settings, "AI_FEATURES_ENABLED", True)

    response = _draft(client, _h(owner["access_token"]), channel="email")

    assert response.status_code == 502


def test_a_blank_or_oversized_brief_is_refused_before_any_call(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-draft-brief")
    fake = FakeAI(reply='{"subject": "", "body": "Hi"}')
    _use_ai(monkeypatch, fake)
    monkeypatch.setattr(settings, "AI_FEATURES_ENABLED", True)
    headers = _h(owner["access_token"])

    blank = _draft(client, headers, brief="   ")
    oversized = _draft(client, headers, brief="x" * (ai_drafts.MAX_BRIEF_CHARACTERS + 1))

    assert blank.status_code == 422
    assert oversized.status_code == 422
    assert fake.calls == []


def test_a_viewer_cannot_request_a_draft(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-draft-viewer")
    viewer = _h(seed.login(seed.member(owner["tenant_id"], "viewer", "acme-draft-viewer")))
    _use_ai(monkeypatch, FakeAI(reply='{"subject": "", "body": "Hi"}'))
    monkeypatch.setattr(settings, "AI_FEATURES_ENABLED", True)

    assert _draft(client, viewer).status_code == 403


def test_a_draft_brief_is_the_only_content_sent_to_the_provider(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-draft-scope")
    fake = FakeAI(reply='{"subject": "", "body": "Hi"}')
    _use_ai(monkeypatch, fake)
    monkeypatch.setattr(settings, "AI_FEATURES_ENABLED", True)
    _contact(client, _h(owner["access_token"]), "Ada", phone="+15550251", tags=["vip"])

    _draft(client, _h(owner["access_token"]), brief="Spring sale")

    sent = fake.calls[0][0][0]["content"]
    assert "Spring sale" in sent
    assert "+15550251" not in sent and "Ada" not in sent
