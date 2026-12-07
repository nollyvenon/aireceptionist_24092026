"""Checkout, plan changes, cancellation, the billing portal and invoices, against the fake Stripe API.

The end-to-end test at the bottom is the phase's done-when: a plan change completes through Stripe.
"""

import json
import time

from fastapi.testclient import TestClient

from app.config import settings
from app.models.models import Subscription, Tenant
from tests.billing_fakes import (
    PRICE_BUSINESS,
    PRICE_PROFESSIONAL,
    FakeStripe,
    event_for,
    install,
    invoice_object,
    post_event,
)
from tests.support import Seed, rows, update_row

CHECKOUT = "/api/v1/billing/checkout"
UPGRADE = "/api/v1/billing/upgrade"
CANCEL = "/api/v1/billing/cancel"
PORTAL = "/api/v1/billing/portal"
INVOICES = "/api/v1/billing/invoices"
SUBSCRIPTION = "/api/v1/billing/subscription"


def _checkout_event(tenant_id, customer: str = "cus_test_000001"):
    return event_for(
        "checkout.session.completed",
        {
            "id": "cs_test_e2e",
            "object": "checkout.session",
            "mode": "subscription",
            "customer": customer,
            "client_reference_id": str(tenant_id),
            "metadata": {"tenant_id": str(tenant_id)},
        },
    )


def _subscribe(
    client: TestClient, fake: FakeStripe, owner: dict, price: str = PRICE_PROFESSIONAL
) -> dict:
    """What Stripe does once a Checkout page is paid: the customer and the subscription are created, and both are announced."""
    customer = next(iter(fake.customers), "cus_test_000001")
    assert (
        post_event(client, _checkout_event(owner["tenant_id"], customer)).status_code
        == 200
    )
    subscription = fake.create_subscription(
        customer_id=customer, tenant_id=str(owner["tenant_id"]), price_id=price
    )
    response = post_event(
        client,
        event_for(
            "customer.subscription.created", subscription, created=int(time.time())
        ),
    )
    assert response.status_code == 200, response.text
    return subscription


def _subscription_row(tenant_id) -> Subscription:
    (row,) = rows(Subscription, Subscription.tenant_id == tenant_id)
    return row


def _headers(owner: dict) -> dict:
    return Seed.headers(owner["access_token"])


# --- checkout -------------------------------------------------------------------


def test_the_owner_starts_checkout_for_a_paid_plan(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    fake = install(monkeypatch)
    owner = seed.owner("acme-checkout")

    response = client.post(
        CHECKOUT, json={"plan": "professional"}, headers=_headers(owner)
    )

    assert response.status_code == 200
    assert response.json()["checkout_url"].startswith(
        "https://checkout.stripe.test/pay/cs_test_"
    )
    customer = fake.requests_to("POST", "/v1/customers")[0]
    assert customer["idempotency_key"] == f"customer-{owner['tenant_id']}"
    assert ("metadata[tenant_id]", str(owner["tenant_id"])) in customer["pairs"]
    session = fake.requests_to("POST", "/v1/checkout/sessions")[0]
    pairs = dict(session["pairs"])
    assert pairs["line_items[0][price]"] == PRICE_PROFESSIONAL
    assert pairs["success_url"].endswith("/dashboard/billing?checkout=success")
    assert pairs["cancel_url"].endswith("/dashboard/billing?checkout=cancelled")
    assert session["idempotency_key"].startswith("checkout-")
    assert session["version"] == "2024-06-20"
    assert (
        rows(Tenant, Tenant.id == owner["tenant_id"])[0].stripe_customer_id
        == "cus_test_000001"
    )


def test_a_second_checkout_reuses_the_stripe_customer(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    fake = install(monkeypatch)
    owner = seed.owner("acme-checkout-again")

    client.post(CHECKOUT, json={"plan": "professional"}, headers=_headers(owner))
    client.post(CHECKOUT, json={"plan": "business"}, headers=_headers(owner))

    assert len(fake.requests_to("POST", "/v1/customers")) == 1
    assert len(fake.requests_to("POST", "/v1/checkout/sessions")) == 2


def test_checkout_is_refused_for_the_free_plan_and_for_unknown_plans(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-checkout-bad")

    free = client.post(CHECKOUT, json={"plan": "starter"}, headers=_headers(owner))
    unknown = client.post(CHECKOUT, json={"plan": "platinum"}, headers=_headers(owner))

    assert free.status_code == 400
    assert free.json() == {
        "detail": "The Starter plan is free and does not need checkout."
    }
    assert unknown.status_code == 400
    assert unknown.json() == {"detail": "Invalid plan"}


def test_checkout_needs_a_plan_in_the_body(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-checkout-body")

    assert client.post(CHECKOUT, json={}, headers=_headers(owner)).status_code == 422


def test_checkout_is_refused_while_a_stripe_subscription_is_active(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-checkout-active")
    row = seed.subscription(owner["tenant_id"], plan="professional", status="active")
    update_row(Subscription, row, stripe_subscription_id="sub_existing")

    response = client.post(CHECKOUT, json={"plan": "business"}, headers=_headers(owner))

    assert response.status_code == 409
    assert response.json()["detail"].startswith(
        "This workspace already has an active subscription"
    )


def test_checkout_is_unavailable_until_the_plan_price_is_configured(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch, prices=False)
    owner = seed.owner("acme-checkout-price")

    response = client.post(
        CHECKOUT, json={"plan": "professional"}, headers=_headers(owner)
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "The Professional plan is not available to buy yet."
    }


def test_checkout_reports_billing_as_not_configured_without_a_platform_key(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "sk_test_")
    monkeypatch.setattr(settings, "STRIPE_PRICE_PROFESSIONAL", PRICE_PROFESSIONAL)
    owner = seed.owner("acme-checkout-nokey")

    response = client.post(
        CHECKOUT, json={"plan": "professional"}, headers=_headers(owner)
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Billing is not configured on this platform."}


def test_a_stripe_rejection_is_reported_without_stripes_own_message(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    fake = install(monkeypatch)
    owner = seed.owner("acme-checkout-rejected")
    fake.fail_next(402, "No such customer: 'cus_secret_detail'", "resource_missing")

    response = client.post(
        CHECKOUT, json={"plan": "professional"}, headers=_headers(owner)
    )

    assert response.status_code == 502
    assert response.json() == {
        "detail": "The payment provider rejected the request. Try again or contact support."
    }
    assert "cus_secret_detail" not in response.text


def test_an_unreachable_stripe_is_reported_as_bad_gateway(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    fake = install(monkeypatch)
    fake.unreachable = True
    owner = seed.owner("acme-checkout-down")

    response = client.post(
        CHECKOUT, json={"plan": "professional"}, headers=_headers(owner)
    )

    assert response.status_code == 502
    assert response.json() == {
        "detail": "The payment provider could not be reached. Try again shortly."
    }


def test_managers_and_receptionists_cannot_start_checkout(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-checkout-roles")
    manager = seed.login(
        seed.member(owner["tenant_id"], "manager", "acme-checkout-roles")
    )

    response = client.post(
        CHECKOUT, json={"plan": "professional"}, headers=Seed.headers(manager)
    )

    assert response.status_code == 403


# --- plan changes ---------------------------------------------------------------


def test_a_subscribed_workspace_moves_between_paid_plans_with_proration(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    fake = install(monkeypatch)
    owner = seed.owner("acme-change")
    _subscribe(client, fake, owner)

    upgraded = client.post(
        UPGRADE, params={"new_plan": "business"}, headers=_headers(owner)
    )
    downgraded = client.post(
        UPGRADE, params={"new_plan": "professional"}, headers=_headers(owner)
    )

    assert upgraded.json() == {"status": "upgraded", "new_plan": "business"}
    assert downgraded.json() == {"status": "downgraded", "new_plan": "professional"}
    updates = fake.requests_to(
        "POST", f"/v1/subscriptions/{fake_subscription_id(fake)}"
    )
    first = dict(updates[0]["pairs"])
    assert first["items[0][price]"] == PRICE_BUSINESS
    assert first["proration_behavior"] == "create_prorations"
    assert updates[0]["idempotency_key"].startswith("plan-")
    assert (
        client.get(SUBSCRIPTION, headers=_headers(owner)).json()["plan"]
        == "professional"
    )


def fake_subscription_id(fake: FakeStripe) -> str:
    return next(iter(fake.subscriptions))


def test_choosing_the_current_plan_changes_nothing(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    fake = install(monkeypatch)
    owner = seed.owner("acme-change-same")
    _subscribe(client, fake, owner)
    before = len(fake.requests)

    response = client.post(
        UPGRADE, params={"new_plan": "professional"}, headers=_headers(owner)
    )

    assert response.json() == {"status": "unchanged", "new_plan": "professional"}
    assert len(fake.requests) == before


def test_a_rejected_plan_change_is_reported_and_the_plan_stays(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    fake = install(monkeypatch)
    owner = seed.owner("acme-change-rejected")
    _subscribe(client, fake, owner)
    fake.fail_next(402, "Your card was declined.", "card_declined")

    response = client.post(
        UPGRADE, params={"new_plan": "business"}, headers=_headers(owner)
    )

    assert response.status_code == 502
    assert "declined" not in response.text
    assert rows(Tenant, Tenant.id == owner["tenant_id"])[0].plan == "professional"


def test_a_plan_change_for_a_price_that_is_not_configured_is_unavailable(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    fake = install(monkeypatch)
    owner = seed.owner("acme-change-noprice")
    _subscribe(client, fake, owner)
    monkeypatch.setattr(settings, "STRIPE_PRICE_BUSINESS", "")

    response = client.post(
        UPGRADE, params={"new_plan": "business"}, headers=_headers(owner)
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "The Business plan is not available to buy yet."
    }


def test_choosing_a_paid_plan_again_resumes_a_scheduled_cancellation(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    fake = install(monkeypatch)
    owner = seed.owner("acme-change-resume")
    subscription = _subscribe(client, fake, owner)
    client.post(CANCEL, headers=_headers(owner))
    assert fake.subscriptions[subscription["id"]]["cancel_at_period_end"] is True

    response = client.post(
        UPGRADE, params={"new_plan": "professional"}, headers=_headers(owner)
    )

    assert response.json() == {"status": "resumed", "new_plan": "professional"}
    assert fake.subscriptions[subscription["id"]]["cancel_at_period_end"] is False


def test_moving_to_the_free_plan_schedules_the_end_of_the_subscription(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    fake = install(monkeypatch)
    owner = seed.owner("acme-change-free")
    subscription = _subscribe(client, fake, owner)

    first = client.post(
        UPGRADE, params={"new_plan": "starter"}, headers=_headers(owner)
    )
    posts = len(fake.requests_to("POST", f"/v1/subscriptions/{subscription['id']}"))
    second = client.post(
        UPGRADE, params={"new_plan": "starter"}, headers=_headers(owner)
    )

    assert first.json()["status"] == "downgrade_scheduled"
    assert first.json()["effective_at"] is not None
    assert second.json()["status"] == "downgrade_scheduled"
    assert (
        len(fake.requests_to("POST", f"/v1/subscriptions/{subscription['id']}"))
        == posts
    )
    assert rows(Tenant, Tenant.id == owner["tenant_id"])[0].plan == "professional"
    assert _subscription_row(owner["tenant_id"]).cancel_at_period_end is True


def test_moving_to_the_free_plan_without_a_subscription_is_immediate(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-change-free-now")
    update_row(Tenant, owner["tenant_id"], plan="professional")

    moved = client.post(
        UPGRADE, params={"new_plan": "starter"}, headers=_headers(owner)
    )
    again = client.post(
        UPGRADE, params={"new_plan": "starter"}, headers=_headers(owner)
    )

    assert moved.json() == {"status": "downgraded", "new_plan": "starter"}
    assert again.json() == {"status": "unchanged", "new_plan": "starter"}


def test_a_paid_plan_change_reports_billing_as_not_configured_without_a_platform_key(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("acme-change-nokey")
    row = seed.subscription(owner["tenant_id"], plan="professional", status="active")
    update_row(Subscription, row, stripe_subscription_id="sub_offline")
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "sk_test_")
    monkeypatch.setattr(settings, "STRIPE_PRICE_BUSINESS", PRICE_BUSINESS)

    response = client.post(
        UPGRADE, params={"new_plan": "business"}, headers=_headers(owner)
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Billing is not configured on this platform."}


# --- cancellation ---------------------------------------------------------------


def test_cancelling_a_stripe_subscription_ends_it_at_the_period_end(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    fake = install(monkeypatch)
    owner = seed.owner("acme-cancel-stripe")
    subscription = _subscribe(client, fake, owner)

    first = client.post(CANCEL, headers=_headers(owner))
    posts = len(fake.requests_to("POST", f"/v1/subscriptions/{subscription['id']}"))
    second = client.post(CANCEL, headers=_headers(owner))

    assert first.json()["status"] == "cancel_scheduled"
    assert first.json()["effective_at"] is not None
    assert second.json()["status"] == "cancel_scheduled"
    assert (
        len(fake.requests_to("POST", f"/v1/subscriptions/{subscription['id']}"))
        == posts
    )
    assert fake.subscriptions[subscription["id"]]["cancel_at_period_end"] is True
    assert rows(Tenant, Tenant.id == owner["tenant_id"])[0].plan == "professional"


def test_cancelling_a_subscription_stripe_already_ended_is_recorded_without_a_call(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    fake = install(monkeypatch)
    owner = seed.owner("acme-cancel-ended")
    row = seed.subscription(owner["tenant_id"], plan="professional", status="cancelled")
    update_row(Subscription, row, stripe_subscription_id="sub_gone")

    response = client.post(CANCEL, headers=_headers(owner))

    assert response.json() == {"status": "cancelled"}
    assert fake.requests == []


# --- portal and invoices --------------------------------------------------------


def test_the_billing_portal_needs_a_stripe_customer(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-portal-none")

    response = client.post(PORTAL, headers=_headers(owner))

    assert response.status_code == 409
    assert response.json() == {
        "detail": "No billing account exists yet. Choose a paid plan first."
    }


def test_the_billing_portal_opens_for_a_workspace_with_a_customer(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    fake = install(monkeypatch)
    owner = seed.owner("acme-portal")
    update_row(Tenant, owner["tenant_id"], stripe_customer_id="cus_portal")

    response = client.post(PORTAL, headers=_headers(owner))

    assert response.json() == {"portal_url": "https://billing.stripe.test/p/session"}
    pairs = dict(fake.requests_to("POST", "/v1/billing_portal/sessions")[0]["pairs"])
    assert pairs["customer"] == "cus_portal"
    assert pairs["return_url"].endswith("/dashboard/billing")


def test_invoices_are_listed_newest_first_for_owners_and_managers(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    fake = install(monkeypatch)
    owner = seed.owner("acme-invoices")
    _subscribe(client, fake, owner)
    older = invoice_object(
        "in_older",
        customer="cus_test_000001",
        status="paid",
        subscription=fake_subscription_id(fake),
    )
    newer = invoice_object(
        "in_newer",
        customer="cus_test_000001",
        status="open",
        amount=49900,
        subscription=fake_subscription_id(fake),
    )
    older["created"] -= 3600
    assert post_event(client, event_for("invoice.paid", older)).status_code == 200
    assert post_event(client, event_for("invoice.finalized", newer)).status_code == 200
    manager = seed.login(seed.member(owner["tenant_id"], "manager", "acme-invoices"))

    as_owner = client.get(INVOICES, headers=_headers(owner)).json()
    as_manager = client.get(INVOICES, headers=Seed.headers(manager))

    assert [invoice["number"] for invoice in as_owner] == ["VD-0001", "VD-0001"]
    assert [invoice["status"] for invoice in as_owner] == ["open", "paid"]
    assert as_owner[0]["amount_due_cents"] == 49900
    assert as_owner[0]["hosted_invoice_url"].endswith("/in_newer")
    assert as_owner[0]["invoice_pdf_url"].endswith("/pdf")
    assert as_manager.status_code == 200


def test_a_workspace_with_no_invoices_sees_an_empty_list(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-invoices-empty")

    assert client.get(INVOICES, headers=_headers(owner)).json() == []


def test_receptionists_cannot_read_invoices(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-invoices-staff")
    receptionist = seed.login(
        seed.member(owner["tenant_id"], "receptionist", "acme-invoices-staff")
    )

    assert client.get(INVOICES, headers=Seed.headers(receptionist)).status_code == 403


# --- the done-when: a plan change completes against Stripe test mode -------------


def test_a_plan_change_completes_through_stripe_from_checkout_to_invoice(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    fake = install(monkeypatch)
    owner = seed.owner("acme-e2e")

    checkout = client.post(
        CHECKOUT, json={"plan": "professional"}, headers=_headers(owner)
    )
    assert checkout.status_code == 200
    subscription = _subscribe(client, fake, owner)
    subscribed = client.get(SUBSCRIPTION, headers=_headers(owner)).json()
    assert subscribed["plan"] == "professional"
    assert subscribed["stripe_subscription_id"] == subscription["id"]

    changed = client.post(
        UPGRADE, params={"new_plan": "business"}, headers=_headers(owner)
    )
    assert changed.json() == {"status": "upgraded", "new_plan": "business"}
    # Stripe sends the subscription.updated event for the change it made. Applying it changes nothing new.
    updated = json.loads(json.dumps(fake.subscriptions[subscription["id"]]))
    echoed = post_event(
        client,
        event_for(
            "customer.subscription.updated", updated, created=int(time.time()) + 5
        ),
    )
    assert echoed.json()["outcome"] == "subscription_synced"

    assert (
        client.get(SUBSCRIPTION, headers=_headers(owner)).json()["plan"] == "business"
    )
    usage = client.get("/api/v1/billing/usage", headers=_headers(owner)).json()
    assert usage["plan"] == "business"
    assert usage["calls_limit"] == 15_000
