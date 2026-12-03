"""Inbox queues and the daily message cap, which counts every channel a contact is messaged on."""

from datetime import timedelta
from uuid import UUID

from fastapi.testclient import TestClient

from app.config import settings
from app.models.models import Contact
from app.services import messaging
from app.services.clock import utc_now
from app.services.messaging_policy import send_block_reason
from tests.support import Seed, run_db
from tests.test_messaging_api import _contact, _grant, _h, _inbound


def _conversation_ids(client: TestClient, headers: dict, queue: str) -> list[str]:
    response = client.get("/api/v1/conversations", params={"queue": queue}, headers=headers)
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()["items"]]


def test_an_unknown_queue_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-queue-bad")

    response = client.get("/api/v1/conversations", params={"queue": "sales"}, headers=_h(owner["access_token"]))

    assert response.status_code == 422


def test_the_queues_split_unassigned_and_mine_from_everything(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-queue")
    headers = _h(owner["access_token"])
    seed.phone_number(owner["tenant_id"], "+15550100")
    _inbound(seed, owner["tenant_id"], "+15550301", "Hello", "SMq1")
    _inbound(seed, owner["tenant_id"], "+15550302", "Hello again", "SMq2")
    everything = _conversation_ids(client, headers, "all")
    assigned, unassigned = everything[0], everything[1]
    client.patch(f"/api/v1/conversations/{assigned}", json={"assignee_id": str(owner["user_id"])}, headers=headers)

    assert set(_conversation_ids(client, headers, "unassigned")) == {unassigned}
    assert _conversation_ids(client, headers, "mine") == [assigned]
    assert set(_conversation_ids(client, headers, "all")) == {assigned, unassigned}


def test_my_queue_is_only_what_is_assigned_to_me(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-queue-other")
    headers = _h(owner["access_token"])
    seed.phone_number(owner["tenant_id"], "+15550100")
    _inbound(seed, owner["tenant_id"], "+15550311", "Hello", "SMq3")
    conversation = _conversation_ids(client, headers, "all")[0]
    client.patch(f"/api/v1/conversations/{conversation}", json={"assignee_id": str(owner["user_id"])}, headers=headers)
    colleague = _h(seed.login(seed.member(owner["tenant_id"], "staff", "acme-queue-other")))

    assert _conversation_ids(client, colleague, "mine") == []
    assert _conversation_ids(client, colleague, "unassigned") == []
    assert _conversation_ids(client, headers, "mine") == [conversation]


def test_the_daily_cap_is_shared_across_sms_and_email(client: TestClient, seed: Seed, channel, monkeypatch) -> None:
    owner = seed.owner("acme-cap-channels")
    headers = _h(owner["access_token"])
    seed.phone_number(owner["tenant_id"], "+15550100")
    contact = _contact(client, headers, phone="+15550321", email="ada@example.com")
    _grant(client, headers, contact, "sms")
    _grant(client, headers, contact, "email")
    monkeypatch.setattr(settings, "MESSAGE_FREQUENCY_CAP_PER_DAY", 2)
    tenant = owner["tenant_id"]
    outcome: list[str | None] = []

    async def work(db):
        target = await db.get(Contact, UUID(contact))
        await messaging.send_message(db, tenant_id=tenant, contact=target, channel="sms", body="One", moment=utc_now())
        await messaging.send_message(
            db, tenant_id=tenant, contact=target, channel="email", body="Two", subject="Hi", moment=utc_now()
        )
        outcome.append(
            await send_block_reason(db, tenant_id=tenant, contact=target, channel="sms", moment=utc_now())
        )
        await db.commit()

    run_db(work)

    assert outcome == ["The daily message limit for this contact has been reached"]
    assert len(channel.sent) == 2


def test_the_daily_cap_is_not_reached_by_messages_sent_another_day(client: TestClient, seed: Seed, channel, monkeypatch) -> None:
    owner = seed.owner("acme-cap-day")
    headers = _h(owner["access_token"])
    seed.phone_number(owner["tenant_id"], "+15550100")
    contact = _contact(client, headers, phone="+15550331")
    _grant(client, headers, contact, "sms")
    monkeypatch.setattr(settings, "MESSAGE_FREQUENCY_CAP_PER_DAY", 1)
    tenant = owner["tenant_id"]
    outcome: list[str | None] = []

    async def work(db):
        target = await db.get(Contact, UUID(contact))
        yesterday = utc_now() - timedelta(days=2)
        await messaging.send_message(db, tenant_id=tenant, contact=target, channel="sms", body="Old", moment=yesterday)
        outcome.append(
            await send_block_reason(db, tenant_id=tenant, contact=target, channel="sms", moment=utc_now())
        )
        await db.commit()

    run_db(work)

    assert outcome == [None]

