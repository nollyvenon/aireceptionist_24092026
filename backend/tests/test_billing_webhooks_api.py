"""The Stripe webhook end to end: signature first, then one application per event id, in the right order."""

import copy
import json
import time

import pytest
from fastapi.testclient import TestClient

from app.models.models import BillingWebhookEvent, Invoice, Subscription, Tenant
from app.services.billing import sync
from tests.billing_fakes import (
    PRICE_BUSINESS,
    PRICE_PROFESSIONAL,
    WEBHOOK_SECRET,
    event_for,
    install,
    invoice_object,
    post_event,
    sign,
    subscription_object,
)
from tests.support import Seed, rows, update_row

WEBHOOK = "/api/v1/billing/webhooks/stripe"


def _checkout(tenant_id, customer="cus_1", *, customer_as_object=False):
    customer_value = (
        {"id": customer, "object": "customer"} if customer_as_object else customer
    )
    return {
        "id": "cs_test_1",
        "object": "checkout.session",
        "mode": "subscription",
        "customer": customer_value,
        "client_reference_id": str(tenant_id),
        "metadata": {"tenant_id": str(tenant_id)},
    }


def _tenant(tenant_id) -> Tenant:
    (tenant,) = rows(Tenant, Tenant.id == tenant_id)
    return tenant


def _subscriptions(tenant_id) -> list[Subscription]:
    return rows(Subscription, Subscription.tenant_id == tenant_id)


def _link_and_subscribe(
    client: TestClient,
    tenant_id,
    *,
    price=PRICE_PROFESSIONAL,
    sub_id="sub_1",
    created=None,
):
    """The two events a first checkout produces: the session completes, then the subscription is created."""
    assert (
        post_event(
            client, event_for("checkout.session.completed", _checkout(tenant_id))
        ).status_code
        == 200
    )
    subscription = subscription_object(
        sub_id, customer="cus_1", tenant_id=str(tenant_id), price_id=price
    )
    response = post_event(
        client,
        event_for(
            "customer.subscription.created",
            subscription,
            created=created or int(time.time()),
        ),
    )
    assert response.status_code == 200, response.text
    return response


def test_the_webhook_is_closed_until_a_signing_secret_is_configured(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch, webhook_secret="")
    owner = seed.owner("acme-hook-closed")

    response = post_event(
        client, event_for("checkout.session.completed", _checkout(owner["tenant_id"]))
    )

    assert response.status_code == 503
    assert rows(BillingWebhookEvent) == []


def test_a_request_without_a_signature_is_refused_before_anything_is_written(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-unsigned")

    response = client.post(
        WEBHOOK, content=b'{"id":"evt_1"}', headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid signature"}
    assert rows(BillingWebhookEvent) == []
    assert _tenant(owner["tenant_id"]).stripe_customer_id is None


def test_a_request_with_a_mismatched_signature_is_refused(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-forged")
    body = json.dumps(
        event_for("checkout.session.completed", _checkout(owner["tenant_id"]))
    ).encode()

    response = client.post(
        WEBHOOK,
        content=body,
        headers={
            "Stripe-Signature": f"t={int(time.time())},v1={'0' * 64}",
            "Content-Type": "application/json",
        },
    )

    assert response.status_code == 400
    assert rows(BillingWebhookEvent) == []


def test_a_signature_from_another_secret_is_refused(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-other-secret")

    response = post_event(
        client,
        event_for("checkout.session.completed", _checkout(owner["tenant_id"])),
        secret="whsec_attacker_" + "q" * 24,
    )

    assert response.status_code == 400


@pytest.mark.parametrize("body", [b"not json", b"[]", b'{"id":"evt_1","type":"x"}'])
def test_a_signed_body_that_is_not_an_event_is_refused(
    client: TestClient, monkeypatch, body: bytes
) -> None:
    install(monkeypatch)

    response = client.post(
        WEBHOOK,
        content=body,
        headers={"Stripe-Signature": sign(body), "Content-Type": "application/json"},
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Malformed event"}


def test_a_signed_event_older_than_the_tolerance_is_refused(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-old")
    body = json.dumps(
        event_for("checkout.session.completed", _checkout(owner["tenant_id"]))
    ).encode()

    response = client.post(
        WEBHOOK,
        content=body,
        headers={
            "Stripe-Signature": sign(body, timestamp=int(time.time()) - 3600),
            "Content-Type": "application/json",
        },
    )

    assert response.status_code == 400


def test_checkout_then_subscription_creates_the_plan_and_the_subscription(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-happy")

    response = _link_and_subscribe(client, owner["tenant_id"])

    assert response.json()["outcome"] == "subscription_synced"
    tenant = _tenant(owner["tenant_id"])
    assert tenant.stripe_customer_id == "cus_1"
    assert tenant.plan == "professional"
    (subscription,) = _subscriptions(owner["tenant_id"])
    assert subscription.stripe_subscription_id == "sub_1"
    assert subscription.stripe_price_id == PRICE_PROFESSIONAL
    assert subscription.stripe_subscription_item_id == "si_test_item_1"
    assert subscription.plan == "professional"
    assert subscription.status == "active"
    assert subscription.amount_monthly == 149.0
    assert subscription.currency == "USD"
    assert subscription.billing_cycle_end > subscription.billing_cycle_start
    assert subscription.cancel_at_period_end is False


def test_a_redelivered_event_changes_nothing_the_second_time(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-redeliver")
    _link_and_subscribe(client, owner["tenant_id"])
    subscription = subscription_object(
        "sub_1",
        customer="cus_1",
        tenant_id=str(owner["tenant_id"]),
        price_id=PRICE_BUSINESS,
    )
    event = event_for(
        "customer.subscription.updated", subscription, event_id="evt_same_1"
    )

    first = post_event(client, event)
    second = post_event(client, event)

    assert first.json()["outcome"] == "subscription_synced"
    assert second.status_code == 200
    assert second.json() == {
        "received": True,
        "outcome": "duplicate",
        "event_id": "evt_same_1",
    }
    assert (
        len(
            rows(
                BillingWebhookEvent, BillingWebhookEvent.stripe_event_id == "evt_same_1"
            )
        )
        == 1
    )
    assert len(_subscriptions(owner["tenant_id"])) == 1


def test_a_late_event_cannot_overwrite_a_newer_subscription_state(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-late")
    now = int(time.time())
    _link_and_subscribe(client, owner["tenant_id"], created=now)
    newer = subscription_object(
        "sub_1",
        customer="cus_1",
        tenant_id=str(owner["tenant_id"]),
        price_id=PRICE_BUSINESS,
    )
    applied = post_event(
        client,
        event_for(
            "customer.subscription.updated",
            newer,
            event_id="evt_newer",
            created=now + 60,
        ),
    )
    assert applied.json()["outcome"] == "subscription_synced"

    older = subscription_object(
        "sub_1",
        customer="cus_1",
        tenant_id=str(owner["tenant_id"]),
        price_id=PRICE_PROFESSIONAL,
    )
    late = post_event(
        client,
        event_for(
            "customer.subscription.updated",
            older,
            event_id="evt_older",
            created=now + 10,
        ),
    )

    assert late.json()["outcome"] == "subscription_stale"
    assert _tenant(owner["tenant_id"]).plan == "business"
    (subscription,) = _subscriptions(owner["tenant_id"])
    assert subscription.plan == "business"


def test_a_deleted_subscription_returns_the_workspace_to_the_free_plan(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-deleted")
    _link_and_subscribe(client, owner["tenant_id"], price=PRICE_BUSINESS)
    cancelled = subscription_object(
        "sub_1",
        customer="cus_1",
        tenant_id=str(owner["tenant_id"]),
        price_id=PRICE_BUSINESS,
    )
    cancelled["status"] = "canceled"

    response = post_event(client, event_for("customer.subscription.deleted", cancelled))

    assert response.json()["outcome"] == "subscription_synced"
    assert _tenant(owner["tenant_id"]).plan == "starter"
    (subscription,) = _subscriptions(owner["tenant_id"])
    assert subscription.status == "cancelled"
    assert subscription.cancelled_at is not None


def test_a_subscription_on_an_unknown_price_keeps_the_plan_and_resolves_the_customer(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-price")
    assert (
        post_event(
            client,
            event_for("checkout.session.completed", _checkout(owner["tenant_id"])),
        ).status_code
        == 200
    )
    legacy = subscription_object(
        "sub_legacy", customer="cus_1", tenant_id="", price_id=PRICE_PROFESSIONAL
    )
    legacy["metadata"] = {}
    legacy["items"]["data"][0]["price"] = {
        "id": "price_legacy_2019",
        "unit_amount": 900,
        "currency": "eur",
    }
    legacy.pop("current_period_start")

    response = post_event(client, event_for("customer.subscription.created", legacy))

    assert response.json()["outcome"] == "subscription_synced"
    assert _tenant(owner["tenant_id"]).plan == "starter"
    (subscription,) = _subscriptions(owner["tenant_id"])
    assert subscription.stripe_price_id == "price_legacy_2019"
    assert subscription.amount_monthly == 9.0
    assert subscription.currency == "EUR"
    assert subscription.billing_cycle_start is None


def test_a_local_subscription_with_no_stripe_id_is_adopted_by_the_first_stripe_event(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-adopt")
    seed.subscription(owner["tenant_id"], plan="professional", status="active")
    assert (
        post_event(
            client,
            event_for("checkout.session.completed", _checkout(owner["tenant_id"])),
        ).status_code
        == 200
    )

    response = _link_and_subscribe(client, owner["tenant_id"], price=PRICE_BUSINESS)

    assert response.json()["outcome"] == "subscription_synced"
    (subscription,) = _subscriptions(owner["tenant_id"])
    assert subscription.stripe_subscription_id == "sub_1"
    assert subscription.plan == "business"


def test_a_checkout_completed_with_a_customer_object_and_bad_metadata_still_links(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-object")
    session = _checkout(owner["tenant_id"], customer_as_object=True)
    session["metadata"] = {"tenant_id": "not-a-uuid"}
    session["client_reference_id"] = None
    # The workspace is found through the customer, because the metadata id is not a UUID.
    update_row(Tenant, owner["tenant_id"], stripe_customer_id="cus_1")

    response = post_event(client, event_for("checkout.session.completed", session))

    assert response.json()["outcome"] == "checkout_linked"
    assert _tenant(owner["tenant_id"]).stripe_customer_id == "cus_1"


def test_a_checkout_for_a_one_off_payment_is_not_a_subscription(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-oneoff")
    session = _checkout(owner["tenant_id"])
    session["mode"] = "payment"

    response = post_event(client, event_for("checkout.session.completed", session))

    assert response.json()["outcome"] == "ignored"
    assert _tenant(owner["tenant_id"]).stripe_customer_id is None


def test_an_event_from_the_other_mode_is_recorded_but_not_applied(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-livemode")

    response = post_event(
        client,
        event_for(
            "checkout.session.completed", _checkout(owner["tenant_id"]), livemode=True
        ),
    )

    assert response.json()["outcome"] == "ignored_mode_mismatch"
    assert _tenant(owner["tenant_id"]).stripe_customer_id is None


def test_an_unhandled_event_type_is_acknowledged_and_recorded(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    event = event_for("charge.succeeded", {"id": "ch_1", "object": "charge"})

    response = post_event(client, event)

    assert response.json()["outcome"] == "ignored"
    (recorded,) = rows(
        BillingWebhookEvent, BillingWebhookEvent.stripe_event_id == event["id"]
    )
    assert recorded.outcome == "ignored"
    assert recorded.event_type == "charge.succeeded"


def test_invoices_are_mirrored_and_updated_as_their_status_changes(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-invoice")
    _link_and_subscribe(client, owner["tenant_id"])
    invoice = invoice_object(
        "in_1", customer="cus_1", status="paid", amount=14900, subscription="sub_1"
    )

    paid = post_event(client, event_for("invoice.paid", invoice))
    failed = copy.deepcopy(invoice)
    failed["status"] = "open"
    failed["amount_paid"] = 0
    post_event(client, event_for("invoice.payment_failed", failed))

    assert paid.json()["outcome"] == "invoice_synced"
    (row,) = rows(Invoice, Invoice.stripe_invoice_id == "in_1")
    assert row.tenant_id == owner["tenant_id"]
    assert row.status == "open"
    assert row.amount_due_cents == 14900
    assert row.amount_paid_cents == 0
    assert row.number == "VD-0001"
    assert row.hosted_invoice_url.endswith("/in_1")
    assert row.invoice_pdf_url.endswith("/pdf")
    assert row.currency == "USD"
    assert row.subscription_id == _subscriptions(owner["tenant_id"])[0].id


def test_an_invoice_can_name_its_subscription_as_an_object_and_a_missing_one_links_nothing(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-invoice-obj")
    assert (
        post_event(
            client,
            event_for("checkout.session.completed", _checkout(owner["tenant_id"])),
        ).status_code
        == 200
    )
    invoice = invoice_object("in_obj", customer="cus_1", status="draft", amount=0)
    invoice["subscription"] = {"id": "sub_not_here"}
    invoice["number"] = None
    invoice["hosted_invoice_url"] = None
    invoice["invoice_pdf"] = None
    invoice["created"] = None
    invoice["period_start"] = None
    invoice["period_end"] = None
    invoice["currency"] = None

    response = post_event(client, event_for("invoice.finalized", invoice))

    assert response.json()["outcome"] == "invoice_synced"
    (row,) = rows(Invoice, Invoice.stripe_invoice_id == "in_obj")
    assert row.subscription_id is None
    assert row.status == "draft"
    assert row.hosted_invoice_url is None
    assert row.issued_at is None
    assert row.currency == "USD"


def test_an_event_for_a_workspace_not_linked_yet_is_retried_later_and_applied_then(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-retry")
    invoice = invoice_object("in_early", customer="cus_1", status="paid")
    event = event_for("invoice.paid", invoice, event_id="evt_early_invoice")

    early = post_event(client, event)

    assert early.status_code == 503
    assert early.json() == {"detail": "The workspace is not linked yet. Retry later."}
    assert (
        rows(
            BillingWebhookEvent,
            BillingWebhookEvent.stripe_event_id == "evt_early_invoice",
        )
        == []
    )
    assert rows(Invoice, Invoice.stripe_invoice_id == "in_early") == []

    assert (
        post_event(
            client,
            event_for("checkout.session.completed", _checkout(owner["tenant_id"])),
        ).status_code
        == 200
    )
    retried = post_event(client, event)

    assert retried.status_code == 200
    assert retried.json()["outcome"] == "invoice_synced"
    assert len(rows(Invoice, Invoice.stripe_invoice_id == "in_early")) == 1


def test_a_failed_handler_rolls_back_the_event_so_stripe_can_retry(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-hook-rollback")
    assert (
        post_event(
            client,
            event_for("checkout.session.completed", _checkout(owner["tenant_id"])),
        ).status_code
        == 200
    )

    def boom(*args, **kwargs):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(sync, "apply_invoice", boom)
    invoice = invoice_object("in_boom", customer="cus_1", status="paid")

    with pytest.raises(RuntimeError):
        post_event(client, event_for("invoice.paid", invoice, event_id="evt_boom"))

    assert (
        rows(BillingWebhookEvent, BillingWebhookEvent.stripe_event_id == "evt_boom")
        == []
    )
    assert rows(Invoice, Invoice.stripe_invoice_id == "in_boom") == []


def test_the_event_id_and_outcome_are_returned_to_stripe(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch, webhook_secret=WEBHOOK_SECRET)
    owner = seed.owner("acme-hook-ack")

    response = post_event(
        client,
        event_for(
            "checkout.session.completed",
            _checkout(owner["tenant_id"]),
            event_id="evt_ack",
        ),
    )

    assert response.json() == {
        "received": True,
        "outcome": "checkout_linked",
        "event_id": "evt_ack",
    }
