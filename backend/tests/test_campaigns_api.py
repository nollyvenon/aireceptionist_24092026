"""Campaigns: audience snapshot, policy at send time, pause, resume, cancel and stale dispatches."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.models.models import CampaignRecipient, Message
from app.services.clock import utc_now
from app.services.jobs import run_due_jobs
from tests.support import Seed, rows, run_db
from tests.test_messaging_api import _grant, _h


def _contact(client: TestClient, headers: dict, name: str, *, phone: str | None, tags: list[str] | None = None) -> str:
    body: dict = {"first_name": name}
    if phone is not None:
        body["phone"] = phone
    if tags is not None:
        body["tags"] = tags
    response = client.post("/api/v1/contacts", json=body, headers=headers)
    assert response.status_code in (200, 201), response.text
    return response.json()["id"]


def _campaign(client: TestClient, headers: dict, **overrides) -> dict:
    body = {
        "name": "Spring offer",
        "channel": "sms",
        "body": "Book before Friday and get 10% off.",
        "segment": {"tag": "vip"},
    }
    body.update(overrides)
    response = client.post("/api/v1/campaigns", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _run_jobs() -> None:
    async def work(db):
        return await run_due_jobs(db, worker_id="test-worker", limit=100, now=utc_now() + timedelta(minutes=1))

    run_db(work)


def _recipients(campaign_id: str) -> dict[str, int]:
    counts = {"pending": 0, "sent": 0, "failed": 0, "skipped": 0}
    for recipient in rows(CampaignRecipient, CampaignRecipient.campaign_id == campaign_id):
        counts[recipient.status] += 1
    return counts


def test_an_email_campaign_needs_a_subject(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-camp-subject")

    response = client.post(
        "/api/v1/campaigns",
        json={"name": "Newsletter", "channel": "email", "body": "Hello"},
        headers=_h(owner["access_token"]),
    )

    assert response.status_code == 422


def test_a_text_campaign_body_over_the_limit_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-camp-length")

    response = client.post(
        "/api/v1/campaigns",
        json={"name": "Long", "channel": "sms", "body": "x" * 1601},
        headers=_h(owner["access_token"]),
    )

    assert response.status_code == 422


def test_the_preview_counts_who_would_be_reached_and_why_not(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-camp-preview")
    headers = _h(owner["access_token"])
    consenting = _contact(client, headers, "Ada", phone="+15550101", tags=["vip"])
    _grant(client, headers, consenting)
    _contact(client, headers, "Grace", phone="+15550102", tags=["vip"])
    _contact(client, headers, "Linus", phone=None, tags=["vip"])
    _contact(client, headers, "Ignored", phone="+15550104", tags=["other"])
    campaign = _campaign(client, headers)

    preview = client.get(f"/api/v1/campaigns/{campaign['id']}/audience", headers=headers).json()

    assert preview["matched"] == 3
    assert preview["eligible"] == 1
    assert preview["blocked"] == {
        "No consent is recorded to contact the person by sms": 1,
        "The contact has no address for this channel": 1,
    }


def test_a_scheduled_campaign_reaches_consenting_contacts_and_skips_the_rest(
    client: TestClient, seed: Seed, channel
) -> None:
    owner = seed.owner("acme-camp-send")
    headers = _h(owner["access_token"])
    consenting = _contact(client, headers, "Ada", phone="+15550101", tags=["vip"])
    _grant(client, headers, consenting)
    _contact(client, headers, "Grace", phone="+15550102", tags=["vip"])
    campaign = _campaign(client, headers)

    response = client.post(f"/api/v1/campaigns/{campaign['id']}/schedule", json={}, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "scheduled"
    _run_jobs()

    final = client.get(f"/api/v1/campaigns/{campaign['id']}", headers=headers).json()
    assert final["status"] == "completed"
    assert final["recipients"] == {"pending": 0, "sent": 1, "failed": 0, "skipped": 1}
    assert channel.sent == [("+15550101", "Book before Friday and get 10% off.", None)]
    assert len(rows(Message, Message.campaign_id == campaign["id"])) == 1


def test_consent_withdrawn_after_scheduling_is_honoured_at_send_time(
    client: TestClient, seed: Seed, channel
) -> None:
    owner = seed.owner("acme-camp-withdraw")
    headers = _h(owner["access_token"])
    contact = _contact(client, headers, "Ada", phone="+15550101", tags=["vip"])
    _grant(client, headers, contact)
    campaign = _campaign(client, headers)
    client.post(f"/api/v1/campaigns/{campaign['id']}/schedule", json={}, headers=headers)
    client.post(
        f"/api/v1/contacts/{contact}/consent",
        json={"channel": "sms", "status": "revoked", "source": "phone call"},
        headers=headers,
    )

    _run_jobs()

    assert channel.sent == []
    skipped = rows(CampaignRecipient, CampaignRecipient.campaign_id == campaign["id"])
    assert skipped[0].reason == "The contact has opted out of sms"


def test_a_paused_campaign_sends_nothing_until_it_is_resumed(client: TestClient, seed: Seed, channel) -> None:
    owner = seed.owner("acme-camp-pause")
    headers = _h(owner["access_token"])
    contact = _contact(client, headers, "Ada", phone="+15550101", tags=["vip"])
    _grant(client, headers, contact)
    campaign = _campaign(client, headers)
    client.post(f"/api/v1/campaigns/{campaign['id']}/schedule", json={}, headers=headers)

    paused = client.post(f"/api/v1/campaigns/{campaign['id']}/pause", headers=headers)
    _run_jobs()
    assert paused.json()["status"] == "paused"
    assert channel.sent == []
    assert _recipients(campaign["id"])["pending"] == 1

    resumed = client.post(f"/api/v1/campaigns/{campaign['id']}/resume", headers=headers)
    _run_jobs()

    assert resumed.json()["status"] == "scheduled"
    assert len(channel.sent) == 1
    assert _recipients(campaign["id"])["sent"] == 1


def test_a_stale_dispatch_from_before_a_resume_never_sends_twice(client: TestClient, seed: Seed, channel) -> None:
    owner = seed.owner("acme-camp-stale")
    headers = _h(owner["access_token"])
    contact = _contact(client, headers, "Ada", phone="+15550101", tags=["vip"])
    _grant(client, headers, contact)
    campaign = _campaign(client, headers)
    client.post(f"/api/v1/campaigns/{campaign['id']}/schedule", json={}, headers=headers)
    client.post(f"/api/v1/campaigns/{campaign['id']}/pause", headers=headers)
    client.post(f"/api/v1/campaigns/{campaign['id']}/resume", headers=headers)

    _run_jobs()

    assert len(channel.sent) == 1


def test_cancelling_a_scheduled_campaign_skips_its_pending_recipients(
    client: TestClient, seed: Seed, channel
) -> None:
    owner = seed.owner("acme-camp-cancel")
    headers = _h(owner["access_token"])
    contact = _contact(client, headers, "Ada", phone="+15550101", tags=["vip"])
    _grant(client, headers, contact)
    campaign = _campaign(client, headers)
    client.post(f"/api/v1/campaigns/{campaign['id']}/schedule", json={}, headers=headers)

    cancelled = client.post(f"/api/v1/campaigns/{campaign['id']}/cancel", headers=headers)
    _run_jobs()

    assert cancelled.json()["status"] == "cancelled"
    assert channel.sent == []
    assert _recipients(campaign["id"])["skipped"] == 1


def test_a_draft_can_be_cancelled_and_then_no_longer_scheduled(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-camp-draft-cancel")
    headers = _h(owner["access_token"])
    campaign = _campaign(client, headers)

    cancelled = client.post(f"/api/v1/campaigns/{campaign['id']}/cancel", headers=headers)
    again = client.post(f"/api/v1/campaigns/{campaign['id']}/cancel", headers=headers)
    scheduled = client.post(f"/api/v1/campaigns/{campaign['id']}/schedule", json={}, headers=headers)

    assert cancelled.json()["status"] == "cancelled"
    assert again.status_code == 409
    assert scheduled.status_code == 409


def test_a_scheduled_campaign_cannot_be_scheduled_again_or_edited(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-camp-locked")
    headers = _h(owner["access_token"])
    contact = _contact(client, headers, "Ada", phone="+15550101", tags=["vip"])
    _grant(client, headers, contact)
    campaign = _campaign(client, headers)
    client.post(f"/api/v1/campaigns/{campaign['id']}/schedule", json={}, headers=headers)

    again = client.post(f"/api/v1/campaigns/{campaign['id']}/schedule", json={}, headers=headers)
    edit = client.patch(f"/api/v1/campaigns/{campaign['id']}", json={"name": "Renamed"}, headers=headers)

    assert again.status_code == 409
    assert edit.status_code == 409


def test_a_segment_that_matches_nobody_cannot_be_scheduled(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-camp-empty")
    headers = _h(owner["access_token"])
    campaign = _campaign(client, headers, segment={"tag": "nobody-has-this"})

    response = client.post(f"/api/v1/campaigns/{campaign['id']}/schedule", json={}, headers=headers)

    assert response.status_code == 422
    assert response.json()["detail"] == "No contacts match this segment"


def test_pausing_or_resuming_out_of_turn_is_a_conflict(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-camp-turns")
    headers = _h(owner["access_token"])
    campaign = _campaign(client, headers)

    assert client.post(f"/api/v1/campaigns/{campaign['id']}/pause", headers=headers).status_code == 409
    assert client.post(f"/api/v1/campaigns/{campaign['id']}/resume", headers=headers).status_code == 409


def test_a_campaign_can_be_scheduled_for_a_later_time_with_a_timezone(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-camp-later")
    headers = _h(owner["access_token"])
    contact = _contact(client, headers, "Ada", phone="+15550101", tags=["vip"])
    _grant(client, headers, contact)
    campaign = _campaign(client, headers)
    later = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()

    response = client.post(f"/api/v1/campaigns/{campaign['id']}/schedule", json={"scheduled_at": later}, headers=headers)

    assert response.status_code == 200
    assert response.json()["scheduled_at"].startswith((datetime.now(timezone.utc) + timedelta(days=2)).strftime("%Y-%m-%d"))


def test_the_audience_cap_refuses_a_segment_that_is_too_large(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    from app.services import campaigns as service

    monkeypatch.setattr(service, "MAX_AUDIENCE", 1)
    owner = seed.owner("acme-camp-cap")
    headers = _h(owner["access_token"])
    _contact(client, headers, "Ada", phone="+15550101", tags=["vip"])
    _contact(client, headers, "Grace", phone="+15550102", tags=["vip"])
    campaign = _campaign(client, headers)

    response = client.post(f"/api/v1/campaigns/{campaign['id']}/schedule", json={}, headers=headers)

    assert response.status_code == 422
    assert "more than 1 contacts" in response.json()["detail"]


def test_campaigns_are_listed_and_filtered_by_status(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-camp-list")
    headers = _h(owner["access_token"])
    _campaign(client, headers, name="One")
    _campaign(client, headers, name="Two")

    everything = client.get("/api/v1/campaigns", headers=headers).json()
    drafts = client.get("/api/v1/campaigns?status=draft", headers=headers).json()
    unknown = client.get("/api/v1/campaigns?status=bogus", headers=headers)

    assert everything["total"] == 2
    assert drafts["total"] == 2
    assert unknown.status_code == 422


def test_a_campaign_is_invisible_to_another_workspace(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-camp-iso")
    other = seed.owner("globex-camp-iso")
    campaign = _campaign(client, _h(owner["access_token"]))

    assert client.get(f"/api/v1/campaigns/{campaign['id']}", headers=_h(other["access_token"])).status_code == 404


def test_editing_a_draft_validates_the_channel_and_subject(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-camp-edit")
    headers = _h(owner["access_token"])
    campaign = _campaign(client, headers)

    to_email = client.patch(f"/api/v1/campaigns/{campaign['id']}", json={"channel": "email"}, headers=headers)
    long_text = client.patch(f"/api/v1/campaigns/{campaign['id']}", json={"channel": "sms", "body": "y" * 1601}, headers=headers)
    renamed = client.patch(f"/api/v1/campaigns/{campaign['id']}", json={"name": "  Summer  "}, headers=headers)

    assert to_email.status_code == 422
    assert long_text.status_code == 422
    assert renamed.json()["name"] == "Summer"


def test_the_campaign_creation_is_audited(client: TestClient, seed: Seed) -> None:
    from app.models.models import AuditLog

    owner = seed.owner("acme-camp-audit")
    campaign = _campaign(client, _h(owner["access_token"]))

    entries = rows(AuditLog, AuditLog.resource_id == campaign["id"])
    assert [entry.action for entry in entries] == ["campaign.create"]


def test_tags_given_when_a_contact_is_created_are_kept(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-camp-tags")
    headers = _h(owner["access_token"])

    contact = _contact(client, headers, "Ada", phone="+15550101", tags=["vip", "spring"])
    fetched = client.get(f"/api/v1/contacts/{contact}", headers=headers).json()

    assert fetched["tags"] == ["vip", "spring"]
