"""Stripe billing: checkout, plan changes, cancellation, the billing portal, admin prices, and webhooks."""

import hashlib
import hmac
import json
import time
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.models import AuditLog, PlanPrice, ProviderConnection, Subscription, Tenant
from app.security.secret_box import get_secret_box
from app.services import stripe_billing
from tests.support import Seed, connect_provider, rows, sync_engine, update_row

WEBHOOK_SECRET = "whsec_" + "w" * 24
OTHER_SECRET = "whsec_" + "x" * 24
STRIPE = {
    "secret_key": "sk_test_" + "e" * 24,
    "publishable_key": "pk_test_" + "f" * 24,
    "webhook_secret": WEBHOOK_SECRET,
}


def _headers(owner: dict) -> dict:
    return Seed.headers(owner["access_token"])


def _sign(secret: str, payload: bytes) -> str:
    timestamp = int(time.time())
    digest = hmac.new(secret.encode(), f"{timestamp}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def _post_webhook(client: TestClient, tenant_id, event: dict, secret: str = WEBHOOK_SECRET):
    payload = json.dumps(event).encode()
    return client.post(
        f"/api/v1/billing/stripe/webhook/{tenant_id}",
        content=payload,
        headers={"Stripe-Signature": _sign(secret, payload), "Content-Type": "application/json"},
    )


def _checkout_completed(tenant_id, plan: str = "professional", subscription: str = "sub_1") -> dict:
    return {
        "id": "evt_checkout",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_1",
                "customer": "cus_123",
                "subscription": subscription,
                "metadata": {"tenant_id": str(tenant_id), "plan": plan},
            }
        },
    }


def _subscription_event(kind: str, status: str, subscription: str = "sub_1") -> dict:
    return {
        "id": f"evt_{kind}",
        "type": kind,
        "data": {
            "object": {
                "id": subscription,
                "status": status,
                "current_period_start": 1767225600,
                "current_period_end": 1769904000,
            }
        },
    }


def _set_price(plan: str, amount_cents: int, currency: str = "USD") -> None:
    with Session(sync_engine) as session:
        session.add(PlanPrice(plan=plan, amount_cents=amount_cents, currency=currency))
        session.commit()


@pytest.fixture
def stripe_calls(monkeypatch):
    """Replace every Stripe network call with a recorder, and price both paid plans."""
    calls: dict = {
        "customers": [],
        "sessions": [],
        "prices": [],
        "modified": [],
        "portals": [],
        "subscription_items": {"sub_1": "si_1"},
    }

    def fake_customer(api_key, *, email, name, tenant_id):
        calls["customers"].append({"api_key": api_key, "email": email, "tenant_id": tenant_id})
        return "cus_123"

    def fake_session(api_key, **params):
        calls["sessions"].append({"api_key": api_key, **params})
        return "https://checkout.stripe.test/session/cs_1"

    def fake_price(api_key, *, plan, amount_cents, currency):
        calls["prices"].append({"plan": plan, "amount_cents": amount_cents, "currency": currency})
        return f"price_{plan}_{amount_cents}"

    def fake_retrieve(api_key, subscription_id):
        return {"id": subscription_id, "items": {"data": [{"id": calls["subscription_items"][subscription_id]}]}}

    def fake_modify(api_key, subscription_id, **params):
        calls["modified"].append({"id": subscription_id, **params})
        return {"id": subscription_id}

    def fake_portal(api_key, *, customer, return_url):
        calls["portals"].append({"customer": customer, "return_url": return_url})
        return "https://billing.stripe.test/portal/p_1"

    monkeypatch.setattr(stripe_billing, "_create_customer", fake_customer)
    monkeypatch.setattr(stripe_billing, "_create_checkout_session", fake_session)
    monkeypatch.setattr(stripe_billing, "_create_price", fake_price)
    monkeypatch.setattr(stripe_billing, "_retrieve_subscription", fake_retrieve)
    monkeypatch.setattr(stripe_billing, "_modify_subscription", fake_modify)
    monkeypatch.setattr(stripe_billing, "_create_portal_session", fake_portal)
    from app.config import settings

    monkeypatch.setattr(settings, "FRONTEND_URL", "https://app.voicedesk.test")
    _set_price("professional", 9900)
    _set_price("business", 19900)
    return calls


def _connected_owner(client: TestClient, seed: Seed, slug: str) -> dict:
    owner = seed.owner(slug)
    connect_provider(client, owner, "stripe", STRIPE)
    return owner


def _make_stripe_subscription(seed: Seed, tenant_id, plan: str = "professional", stripe_id: str = "sub_1") -> UUID:
    """A subscription the way the webhook records one: Stripe-backed, active, with the plan set."""
    subscription_id = seed.subscription(UUID(str(tenant_id)), plan=plan, status="active")
    update_row(Subscription, subscription_id, stripe_subscription_id=stripe_id)
    update_row(Tenant, UUID(str(tenant_id)), plan=plan, stripe_customer_id="cus_123")
    return subscription_id


# --- checkout ----------------------------------------------------------------------------------


def test_checkout_returns_the_stripe_url_and_creates_the_customer_once(
    client: TestClient, seed: Seed, stripe_calls
) -> None:
    owner = _connected_owner(client, seed, "acme-checkout")

    response = client.post("/api/v1/billing/checkout", json={"plan": "professional"}, headers=_headers(owner))

    assert response.status_code == 200
    assert response.json() == {"url": "https://checkout.stripe.test/session/cs_1", "changed": False, "plan": None}
    (customer,) = stripe_calls["customers"]
    assert customer["api_key"] == STRIPE["secret_key"]
    assert customer["email"] == "owner@acme-checkout.example.com"
    (session,) = stripe_calls["sessions"]
    assert session["mode"] == "subscription"
    assert session["customer"] == "cus_123"
    assert session["client_reference_id"] == str(owner["tenant_id"])
    assert session["metadata"] == {"tenant_id": str(owner["tenant_id"]), "plan": "professional"}
    assert session["line_items"][0]["price_data"]["unit_amount"] == 9900
    assert session["line_items"][0]["price_data"]["currency"] == "usd"
    assert session["line_items"][0]["price_data"]["recurring"] == {"interval": "month"}
    assert session["success_url"] == "https://app.voicedesk.test/dashboard/settings?checkout=success"
    assert session["cancel_url"] == "https://app.voicedesk.test/dashboard/settings?checkout=cancelled"
    (tenant,) = rows(Tenant, Tenant.id == UUID(str(owner["tenant_id"])))
    assert tenant.stripe_customer_id == "cus_123"


def test_checkout_reuses_the_saved_customer(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = _connected_owner(client, seed, "acme-checkout-reuse")
    first = client.post("/api/v1/billing/checkout", json={"plan": "business"}, headers=_headers(owner))
    second = client.post("/api/v1/billing/checkout", json={"plan": "business"}, headers=_headers(owner))

    assert first.status_code == second.status_code == 200
    assert len(stripe_calls["customers"]) == 1
    assert len(stripe_calls["sessions"]) == 2
    assert stripe_calls["sessions"][1]["line_items"][0]["price_data"]["unit_amount"] == 19900


def test_only_paid_plans_can_be_checked_out(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = _connected_owner(client, seed, "acme-checkout-plan")

    for plan in ("starter", "enterprise", "gold"):
        response = client.post("/api/v1/billing/checkout", json={"plan": plan}, headers=_headers(owner))
        assert response.status_code == 400
    assert stripe_calls["sessions"] == []


def test_checkout_refuses_a_plan_an_administrator_has_not_priced(
    client: TestClient, seed: Seed, stripe_calls
) -> None:
    owner = _connected_owner(client, seed, "acme-checkout-price")
    with Session(sync_engine) as session:
        session.execute(PlanPrice.__table__.delete())
        session.commit()

    response = client.post("/api/v1/billing/checkout", json={"plan": "professional"}, headers=_headers(owner))

    assert response.status_code == 503
    assert response.json()["detail"] == "The price for the professional plan has not been set yet."
    assert stripe_calls["sessions"] == []


def test_checkout_needs_stripe_connected(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = seed.owner("acme-checkout-unconnected")

    response = client.post("/api/v1/billing/checkout", json={"plan": "professional"}, headers=_headers(owner))

    assert response.status_code == 503
    assert "Stripe is not connected" in response.json()["detail"]


def test_checkout_asks_for_a_webhook_secret_when_the_saved_credentials_lack_one(
    client: TestClient, seed: Seed, stripe_calls
) -> None:
    owner = _connected_owner(client, seed, "acme-checkout-legacy")
    # Connections saved before the webhook field existed hold no webhook secret. Rewrite the stored row
    # the way the old code did, sealed with the same key, so the legacy path is really exercised.
    legacy = {"secret_key": STRIPE["secret_key"], "publishable_key": STRIPE["publishable_key"]}
    with Session(sync_engine) as session:
        connection = session.execute(
            select(ProviderConnection).where(
                ProviderConnection.tenant_id == UUID(str(owner["tenant_id"])),
                ProviderConnection.provider == "stripe",
            )
        ).scalar_one()
        connection.encrypted_credentials = get_secret_box().seal(legacy)
        session.commit()

    response = client.post("/api/v1/billing/checkout", json={"plan": "professional"}, headers=_headers(owner))

    assert response.status_code == 503
    assert "webhook signing secret" in response.json()["detail"]
    assert stripe_calls["sessions"] == []


def test_a_local_subscription_without_stripe_blocks_a_second_purchase(
    client: TestClient, seed: Seed, stripe_calls
) -> None:
    owner = _connected_owner(client, seed, "acme-checkout-local")
    seed.subscription(UUID(str(owner["tenant_id"])), plan="professional", status="active")

    response = client.post("/api/v1/billing/checkout", json={"plan": "business"}, headers=_headers(owner))

    assert response.status_code == 409
    assert stripe_calls["sessions"] == []
    assert stripe_calls["modified"] == []


def test_checkout_on_a_paid_workspace_changes_the_stripe_subscription_in_place(
    client: TestClient, seed: Seed, stripe_calls
) -> None:
    owner = _connected_owner(client, seed, "acme-change-plan")
    subscription_id = _make_stripe_subscription(seed, owner["tenant_id"], plan="professional")

    response = client.post("/api/v1/billing/checkout", json={"plan": "business"}, headers=_headers(owner))

    assert response.status_code == 200
    assert response.json() == {"url": None, "changed": True, "plan": "business"}
    assert stripe_calls["sessions"] == []
    (change,) = stripe_calls["modified"]
    assert change["id"] == "sub_1"
    assert change["items"] == [{"id": "si_1", "price": "price_business_19900"}]
    assert change["proration_behavior"] == "create_prorations"
    (subscription,) = rows(Subscription, Subscription.id == subscription_id)
    assert subscription.plan == "business"
    assert subscription.amount_monthly == 199.0
    (tenant,) = rows(Tenant, Tenant.id == UUID(str(owner["tenant_id"])))
    assert tenant.plan == "business"


def test_choosing_the_current_plan_again_is_refused(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = _connected_owner(client, seed, "acme-change-same")
    _make_stripe_subscription(seed, owner["tenant_id"], plan="professional")

    response = client.post("/api/v1/billing/checkout", json={"plan": "professional"}, headers=_headers(owner))

    assert response.status_code == 409
    assert stripe_calls["modified"] == []


def test_only_the_owner_can_start_checkout(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = _connected_owner(client, seed, "acme-checkout-members")
    tenant_id = owner["tenant_id"]
    members = {
        role: seed.login(seed.member(tenant_id, role, "acme-checkout-members"))
        for role in ("manager", "receptionist", "viewer")
    }

    for role, token in members.items():
        response = client.post("/api/v1/billing/checkout", json={"plan": "business"}, headers=Seed.headers(token))
        assert response.status_code == 403, role


def test_checkout_requires_sign_in(client: TestClient) -> None:
    response = client.post("/api/v1/billing/checkout", json={"plan": "professional"})

    assert response.status_code == 401


# --- plan prices -------------------------------------------------------------------------------


def test_every_member_can_read_the_prices_an_administrator_set(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = seed.owner("acme-prices-read")
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-prices-read"))

    response = client.get("/api/v1/billing/plans", headers=Seed.headers(viewer))

    assert response.status_code == 200
    assert response.json() == [
        {"plan": "business", "amount_cents": 19900, "currency": "USD"},
        {"plan": "professional", "amount_cents": 9900, "currency": "USD"},
    ]


def test_an_administrator_sets_a_price_and_it_is_audited(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = seed.owner("acme-admin-price")
    admin = seed.login(seed.member(owner["tenant_id"], "super_admin", "acme-admin-price"))

    response = client.put(
        "/api/v1/billing/admin/plan-prices/professional",
        json={"amount_cents": 12900, "currency": "eur"},
        headers=Seed.headers(admin),
    )

    assert response.status_code == 200
    assert response.json() == {"plan": "professional", "amount_cents": 12900, "currency": "EUR"}
    (entry,) = rows(AuditLog, AuditLog.action == "billing.plan_price.update")
    assert entry.changes["before"] == {"plan": "professional", "amount_cents": 9900, "currency": "USD"}
    assert entry.changes["after"]["amount_cents"] == 12900


def test_a_new_price_is_used_by_the_next_checkout(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = _connected_owner(client, seed, "acme-admin-next")
    admin = seed.login(seed.member(owner["tenant_id"], "super_admin", "acme-admin-next"))
    client.put(
        "/api/v1/billing/admin/plan-prices/business",
        json={"amount_cents": 24900},
        headers=Seed.headers(admin),
    )

    client.post("/api/v1/billing/checkout", json={"plan": "business"}, headers=_headers(owner))

    assert stripe_calls["sessions"][0]["line_items"][0]["price_data"]["unit_amount"] == 24900


@pytest.mark.parametrize("role", ["tenant_owner", "manager", "viewer"])
def test_only_platform_administrators_set_prices(client: TestClient, seed: Seed, stripe_calls, role: str) -> None:
    owner = seed.owner(f"acme-price-{role.replace('_', '-')}")
    member = seed.login(seed.member(owner["tenant_id"], role, f"acme-price-{role.replace('_', '-')}"))

    response = client.put(
        "/api/v1/billing/admin/plan-prices/professional",
        json={"amount_cents": 1},
        headers=Seed.headers(member),
    )

    assert response.status_code == 403
    assert rows(AuditLog, AuditLog.action == "billing.plan_price.update") == []


def test_prices_are_only_set_for_paid_plans_and_must_be_positive(
    client: TestClient, seed: Seed, stripe_calls
) -> None:
    owner = seed.owner("acme-price-bad")
    admin = seed.login(seed.member(owner["tenant_id"], "super_admin", "acme-price-bad"))

    starter = client.put(
        "/api/v1/billing/admin/plan-prices/starter", json={"amount_cents": 100}, headers=Seed.headers(admin)
    )
    zero = client.put(
        "/api/v1/billing/admin/plan-prices/professional", json={"amount_cents": 0}, headers=Seed.headers(admin)
    )
    bad_currency = client.put(
        "/api/v1/billing/admin/plan-prices/professional",
        json={"amount_cents": 100, "currency": "dollars"},
        headers=Seed.headers(admin),
    )

    assert starter.status_code == 400
    assert zero.status_code == 422
    assert bad_currency.status_code == 422


# --- cancellation and the billing portal -----------------------------------------------------


def test_cancelling_a_stripe_subscription_schedules_the_end_of_the_period(
    client: TestClient, seed: Seed, stripe_calls
) -> None:
    owner = _connected_owner(client, seed, "acme-cancel-stripe")
    _make_stripe_subscription(seed, owner["tenant_id"], plan="professional")

    response = client.post("/api/v1/billing/cancel", headers=_headers(owner))

    assert response.json() == {"status": "cancellation_scheduled"}
    assert stripe_calls["modified"] == [{"id": "sub_1", "cancel_at_period_end": True}]
    (tenant,) = rows(Tenant, Tenant.id == UUID(str(owner["tenant_id"])))
    assert tenant.plan == "professional"


def test_the_billing_portal_opens_for_a_workspace_with_a_customer(
    client: TestClient, seed: Seed, stripe_calls
) -> None:
    owner = _connected_owner(client, seed, "acme-portal")
    _make_stripe_subscription(seed, owner["tenant_id"])

    response = client.post("/api/v1/billing/portal", headers=_headers(owner))

    assert response.json() == {"url": "https://billing.stripe.test/portal/p_1"}
    (portal,) = stripe_calls["portals"]
    assert portal["customer"] == "cus_123"
    assert portal["return_url"] == "https://app.voicedesk.test/dashboard/settings"


def test_the_billing_portal_needs_a_billing_account_first(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = _connected_owner(client, seed, "acme-portal-none")

    response = client.post("/api/v1/billing/portal", headers=_headers(owner))

    assert response.status_code == 409
    assert stripe_calls["portals"] == []


# --- webhooks -----------------------------------------------------------------------------------


def test_a_signed_checkout_completion_activates_the_plan(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = _connected_owner(client, seed, "acme-hook-complete")
    tenant_id = owner["tenant_id"]

    response = _post_webhook(client, tenant_id, _checkout_completed(tenant_id))

    assert response.status_code == 200
    assert response.json() == {"received": True, "applied": True}
    (tenant,) = rows(Tenant, Tenant.id == UUID(str(tenant_id)))
    assert tenant.plan == "professional"
    assert tenant.stripe_customer_id == "cus_123"
    (subscription,) = rows(Subscription, Subscription.tenant_id == UUID(str(tenant_id)))
    assert subscription.status == "active"
    assert subscription.plan == "professional"
    assert subscription.stripe_subscription_id == "sub_1"
    assert subscription.amount_monthly == 99.0
    assert subscription.currency == "USD"


def test_a_repeated_checkout_completion_changes_nothing_more(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = _connected_owner(client, seed, "acme-hook-repeat")
    tenant_id = owner["tenant_id"]

    _post_webhook(client, tenant_id, _checkout_completed(tenant_id))
    _post_webhook(client, tenant_id, _checkout_completed(tenant_id))

    assert len(rows(Subscription, Subscription.tenant_id == UUID(str(tenant_id)))) == 1


def test_a_webhook_signed_with_another_workspace_secret_is_refused(
    client: TestClient, seed: Seed, stripe_calls
) -> None:
    owner = _connected_owner(client, seed, "acme-hook-forged")
    tenant_id = owner["tenant_id"]

    response = _post_webhook(client, tenant_id, _checkout_completed(tenant_id), secret=OTHER_SECRET)

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid Stripe signature"
    (tenant,) = rows(Tenant, Tenant.id == UUID(str(tenant_id)))
    assert tenant.plan == "starter"
    assert rows(Subscription, Subscription.tenant_id == UUID(str(tenant_id))) == []


def test_a_webhook_without_a_signature_is_refused(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = _connected_owner(client, seed, "acme-hook-nosig")

    response = client.post(
        f"/api/v1/billing/stripe/webhook/{owner['tenant_id']}",
        content=json.dumps(_checkout_completed(owner["tenant_id"])).encode(),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Missing Stripe signature"


def test_a_tampered_payload_fails_the_signature_check(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = _connected_owner(client, seed, "acme-hook-tamper")
    tenant_id = owner["tenant_id"]
    original = json.dumps(_checkout_completed(tenant_id)).encode()
    signature = _sign(WEBHOOK_SECRET, original)
    tampered = original.replace(b'"professional"', b'"business"')

    response = client.post(
        f"/api/v1/billing/stripe/webhook/{tenant_id}",
        content=tampered,
        headers={"Stripe-Signature": signature},
    )

    assert response.status_code == 400


def test_a_completion_naming_another_workspace_is_ignored(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = _connected_owner(client, seed, "acme-hook-cross")
    other = seed.owner("globex-hook-cross")
    other_tenant_id = other["tenant_id"]
    connect_provider(client, other, "stripe", STRIPE)

    response = _post_webhook(client, owner["tenant_id"], _checkout_completed(other_tenant_id))

    assert response.status_code == 200
    assert response.json()["applied"] is False
    (tenant,) = rows(Tenant, Tenant.id == UUID(str(owner["tenant_id"])))
    assert tenant.plan == "starter"
    assert rows(Subscription, Subscription.tenant_id == UUID(str(other_tenant_id))) == []


def test_a_past_due_update_is_stored_with_the_billing_period(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = _connected_owner(client, seed, "acme-hook-due")
    tenant_id = owner["tenant_id"]
    _post_webhook(client, tenant_id, _checkout_completed(tenant_id))

    response = _post_webhook(client, tenant_id, _subscription_event("customer.subscription.updated", "past_due"))

    assert response.json()["applied"] is True
    (subscription,) = rows(Subscription, Subscription.tenant_id == UUID(str(tenant_id)))
    assert subscription.status == "past_due"
    assert subscription.billing_cycle_start is not None
    assert subscription.billing_cycle_end > subscription.billing_cycle_start


def test_a_cancelled_subscription_returns_the_workspace_to_starter(
    client: TestClient, seed: Seed, stripe_calls
) -> None:
    owner = _connected_owner(client, seed, "acme-hook-cancel")
    tenant_id = owner["tenant_id"]
    _post_webhook(client, tenant_id, _checkout_completed(tenant_id))

    response = _post_webhook(client, tenant_id, _subscription_event("customer.subscription.deleted", "canceled"))

    assert response.json()["applied"] is True
    (subscription,) = rows(Subscription, Subscription.tenant_id == UUID(str(tenant_id)))
    assert subscription.status == "cancelled"
    assert subscription.cancelled_at is not None
    (tenant,) = rows(Tenant, Tenant.id == UUID(str(tenant_id)))
    assert tenant.plan == "starter"


def test_an_update_for_an_unknown_subscription_is_ignored(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = _connected_owner(client, seed, "acme-hook-unknown")

    response = _post_webhook(
        client,
        owner["tenant_id"],
        _subscription_event("customer.subscription.updated", "active", subscription="sub_missing"),
    )

    assert response.json() == {"received": True, "applied": False}


def test_event_types_we_do_not_use_are_acknowledged(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = _connected_owner(client, seed, "acme-hook-other")

    response = _post_webhook(
        client,
        owner["tenant_id"],
        {"id": "evt_x", "type": "invoice.created", "data": {"object": {"id": "in_1"}}},
    )

    assert response.json() == {"received": True, "applied": False}


def test_a_webhook_for_an_unknown_workspace_is_not_found(client: TestClient, stripe_calls) -> None:
    unknown = uuid4()

    response = _post_webhook(client, unknown, _checkout_completed(unknown))

    assert response.status_code == 404


def test_a_webhook_for_a_workspace_without_stripe_is_refused(client: TestClient, seed: Seed, stripe_calls) -> None:
    owner = seed.owner("acme-hook-noconn")

    response = _post_webhook(client, owner["tenant_id"], _checkout_completed(owner["tenant_id"]))

    assert response.status_code == 503
