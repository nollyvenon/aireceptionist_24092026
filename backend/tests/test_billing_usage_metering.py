"""Usage metering: what is counted, over which period, and how the usage endpoint reports it."""

from datetime import datetime, timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.models import (
    Call,
    Conversation,
    KnowledgeBaseDoc,
    Message,
    OneTimeToken,
    Subscription,
    Tenant,
)
from app.services.billing.plans import PLANS
from app.services.billing.usage import BillingPeriod, calendar_month, measure
from app.services.clock import utc_now
from tests.support import Seed, run_db, sync_engine, update_row


def _add_message(
    tenant_id: UUID, contact_id: UUID, *, direction: str, channel: str = "sms"
) -> None:
    """One message on the contact's thread for the channel, which is created the first time it is needed."""
    with Session(sync_engine) as session:
        conversation = (
            session.query(Conversation)
            .filter(
                Conversation.tenant_id == tenant_id,
                Conversation.contact_id == contact_id,
                Conversation.channel == channel,
            )
            .one_or_none()
        )
        if conversation is None:
            conversation = Conversation(
                tenant_id=tenant_id, contact_id=contact_id, channel=channel
            )
            session.add(conversation)
            session.flush()
        session.add(
            Message(
                tenant_id=tenant_id,
                conversation_id=conversation.id,
                direction=direction,
                channel=channel,
                status="sent",
                body="Hello",
            )
        )
        session.commit()


def test_usage_counts_calls_minutes_seats_sms_and_storage(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-meter")
    # Starter allows three seats, which the owner, a receptionist and an open invitation already fill.
    # The professional plan leaves room for the expired invitation this test also creates.
    update_row(Tenant, owner["tenant_id"], plan="professional")
    headers = Seed.headers(owner["access_token"])
    seed.member(owner["tenant_id"], "receptionist", "acme-meter")
    inactive = seed.member(owner["tenant_id"], "viewer", "acme-meter")
    seed.set_user_active_by_email(inactive, False)
    invitation = client.post(
        "/api/v1/users/invitations",
        json={"email": "new.person@acme-meter.example.com", "role": "viewer"},
        headers=headers,
    ).json()
    expired = client.post(
        "/api/v1/users/invitations",
        json={"email": "old.person@acme-meter.example.com", "role": "viewer"},
        headers=headers,
    ).json()
    update_row(
        OneTimeToken, UUID(expired["id"]), expires_at=utc_now() - timedelta(days=1)
    )
    call_id = seed.call(owner["tenant_id"])
    update_row(Call, call_id, duration_seconds=90)
    contact_id = seed.contact(owner["tenant_id"], phone="+15550199")
    _add_message(owner["tenant_id"], contact_id, direction="outbound")
    _add_message(owner["tenant_id"], contact_id, direction="inbound")
    _add_message(owner["tenant_id"], contact_id, direction="outbound", channel="email")
    with Session(sync_engine) as session:
        session.add(
            KnowledgeBaseDoc(
                tenant_id=owner["tenant_id"], title="Hours", content="abcd"
            )
        )
        session.commit()

    body = client.get("/api/v1/billing/usage", headers=headers).json()

    professional = PLANS["professional"]
    assert invitation["id"]
    assert body["plan"] == "professional"
    assert body["calls_this_month"] == 1
    assert body["minutes_this_month"] == 1.5
    assert (
        body["seats_used"] == 3
    )  # owner, the active receptionist and the open invitation
    assert body["sms_sent"] == 1
    assert body["storage_gb"] == 0.0
    assert body["calls_limit"] == professional.calls_per_month
    assert body["minutes_limit"] == professional.minutes_per_month
    assert body["seats_limit"] == professional.seats
    assert body["sms_limit"] == professional.sms_per_month
    assert body["storage_limit"] == float(professional.storage_gb)


def test_a_subscription_cycle_that_covers_now_is_the_billing_period(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-cycle")
    headers = Seed.headers(owner["access_token"])
    now = utc_now().replace(microsecond=0)
    seed.subscription(owner["tenant_id"], plan="professional")
    with Session(sync_engine) as session:
        session.query(Subscription).filter(
            Subscription.tenant_id == owner["tenant_id"]
        ).update(
            {
                "billing_cycle_start": now - timedelta(days=2),
                "billing_cycle_end": now + timedelta(days=28),
            }
        )
        session.commit()
    seed.call(owner["tenant_id"], started_at=now - timedelta(days=1))
    seed.call(owner["tenant_id"], started_at=now - timedelta(days=40))

    body = client.get("/api/v1/billing/usage", headers=headers).json()

    assert body["period_start"] == (now - timedelta(days=2)).isoformat()
    assert body["period_end"] == (now + timedelta(days=28)).isoformat()
    assert body["calls_this_month"] == 1


def test_a_lapsed_cycle_falls_back_to_the_calendar_month(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-lapsed")
    headers = Seed.headers(owner["access_token"])
    past = utc_now().replace(microsecond=0) - timedelta(days=90)
    # The tenant's plan is what the entitlements read, so it must match the subscription it was synced from.
    update_row(Tenant, owner["tenant_id"], plan="professional")
    seed.subscription(owner["tenant_id"], plan="professional")
    with Session(sync_engine) as session:
        session.query(Subscription).filter(
            Subscription.tenant_id == owner["tenant_id"]
        ).update(
            {
                "billing_cycle_start": past,
                "billing_cycle_end": past + timedelta(days=30),
            }
        )
        session.commit()

    body = client.get("/api/v1/billing/usage", headers=headers).json()

    assert body["period_start"].endswith("-01T00:00:00")
    assert body["plan"] == "professional"


def test_an_unknown_plan_key_is_measured_against_the_free_plan(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-legacy-plan")
    update_row(Tenant, owner["tenant_id"], plan="legacy")

    body = client.get(
        "/api/v1/billing/usage", headers=Seed.headers(owner["access_token"])
    ).json()

    assert body["plan"] == "starter"
    assert body["calls_limit"] == 500


def test_usage_is_measured_for_any_tenant_the_database_holds(seed: Seed) -> None:
    owner = seed.owner("acme-measure")
    seed.call(owner["tenant_id"])

    snapshot = run_db(lambda db: measure(db, owner["tenant_id"], utc_now()))

    assert snapshot.calls == 1
    assert snapshot.seconds == 0
    assert snapshot.sms_sent == 0
    assert snapshot.storage_bytes == 0
    assert snapshot.minutes == 0.0


def test_calendar_months_end_at_the_next_month_start() -> None:
    december = calendar_month(datetime(2026, 12, 15, 10, 30))
    february = calendar_month(datetime(2026, 2, 3))

    assert december == BillingPeriod(
        start=datetime(2026, 12, 1), end=datetime(2027, 1, 1)
    )
    assert february == BillingPeriod(
        start=datetime(2026, 2, 1), end=datetime(2026, 3, 1)
    )


def test_a_billing_period_includes_its_start_and_excludes_its_end() -> None:
    period = BillingPeriod(start=datetime(2026, 5, 1), end=datetime(2026, 6, 1))

    assert period.contains(datetime(2026, 5, 1))
    assert period.contains(datetime(2026, 5, 31, 23, 59))
    assert not period.contains(datetime(2026, 6, 1))
    assert not period.contains(datetime(2026, 4, 30))
