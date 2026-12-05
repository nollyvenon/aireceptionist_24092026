"""The Stripe REST client: request shapes, pinned version, idempotency keys and every failure it reports."""

import asyncio

import httpx
import pytest

from app.config import settings
from app.services.billing.stripe_gateway import (
    STRIPE_API_VERSION,
    BillingNotConfigured,
    StripeError,
    StripeGateway,
    StripeUnavailable,
    encode_form,
    is_usable_secret_key,
    platform_gateway,
)
from tests.billing_fakes import PRICE_BUSINESS, TEST_SECRET_KEY, FakeStripe


def _gateway(fake: FakeStripe) -> StripeGateway:
    return StripeGateway(TEST_SECRET_KEY, transport=fake.transport())


def test_nested_parameters_are_flattened_into_stripe_bracket_notation() -> None:
    pairs = encode_form(
        {
            "mode": "subscription",
            "line_items": [{"price": "price_1", "quantity": 1}],
            "metadata": {"tenant_id": "t-1", "empty": None},
            "allow_promotion_codes": True,
            "cancel_at_period_end": False,
            "skipped": None,
        }
    )

    assert pairs == [
        ("mode", "subscription"),
        ("line_items[0][price]", "price_1"),
        ("line_items[0][quantity]", "1"),
        ("metadata[tenant_id]", "t-1"),
        ("allow_promotion_codes", "true"),
        ("cancel_at_period_end", "false"),
    ]


@pytest.mark.parametrize(
    ("key", "usable"),
    [
        ("sk_test_" + "a" * 16, True),
        ("sk_live_" + "b" * 24, True),
        ("  sk_test_" + "c" * 16 + "  ", True),
        ("sk_test_", False),
        ("sk_test_short", False),
        ("rk_test_" + "a" * 16, False),
        ("pk_test_" + "a" * 16, False),
        ("", False),
    ],
)
def test_only_secret_keys_in_the_stripe_format_are_usable(
    key: str, usable: bool
) -> None:
    assert is_usable_secret_key(key) is usable


def test_the_gateway_refuses_a_placeholder_key() -> None:
    with pytest.raises(BillingNotConfigured):
        StripeGateway("sk_test_")


def test_the_platform_gateway_is_unavailable_until_a_real_key_is_set(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "sk_test_")

    with pytest.raises(BillingNotConfigured):
        platform_gateway()


def test_the_platform_gateway_uses_the_configured_key(monkeypatch) -> None:
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", TEST_SECRET_KEY)
    fake = FakeStripe()

    gateway = platform_gateway(transport=fake.transport())
    asyncio.run(
        gateway.create_customer(
            email="a@example.com", name="A", tenant_id="t", idempotency_key="k"
        )
    )

    assert fake.requests[0]["auth"] == f"Bearer {TEST_SECRET_KEY}"


def test_every_request_pins_the_stripe_api_version_and_sends_the_bearer_key() -> None:
    fake = FakeStripe()

    asyncio.run(
        _gateway(fake).create_customer(
            email="a@example.com", name="A", tenant_id="t-9", idempotency_key="cust-key"
        )
    )

    request = fake.requests[0]
    assert request["version"] == STRIPE_API_VERSION
    assert request["auth"] == f"Bearer {TEST_SECRET_KEY}"
    assert request["idempotency_key"] == "cust-key"
    assert ("metadata[tenant_id]", "t-9") in request["pairs"]


def test_a_checkout_session_asks_for_one_subscription_with_the_tenant_on_it() -> None:
    fake = FakeStripe()

    url = asyncio.run(
        _gateway(fake).create_checkout_session(
            customer_id="cus_1",
            price_id=PRICE_BUSINESS,
            tenant_id="t-7",
            plan_key="business",
            success_url="https://app.example.com/ok",
            cancel_url="https://app.example.com/no",
            idempotency_key="checkout-key",
        )
    )

    request = fake.requests_to("POST", "/v1/checkout/sessions")[0]
    pairs = dict(request["pairs"])
    assert url.startswith("https://checkout.stripe.test/pay/")
    assert pairs["mode"] == "subscription"
    assert pairs["customer"] == "cus_1"
    assert pairs["line_items[0][price]"] == PRICE_BUSINESS
    assert pairs["subscription_data[metadata][tenant_id]"] == "t-7"
    assert pairs["client_reference_id"] == "t-7"
    assert request["idempotency_key"] == "checkout-key"


def test_a_subscription_is_retrieved_by_id() -> None:
    fake = FakeStripe()
    gateway = _gateway(fake)
    created = fake.create_subscription(
        customer_id="cus_1", tenant_id="t-1", price_id=PRICE_BUSINESS
    )

    fetched = asyncio.run(gateway.retrieve_subscription(created["id"]))

    assert fetched["id"] == created["id"]
    assert fake.requests[-1]["method"] == "GET"


def test_a_missing_subscription_is_reported_with_stripes_message() -> None:
    fake = FakeStripe()

    with pytest.raises(StripeError) as raised:
        asyncio.run(_gateway(fake).retrieve_subscription("sub_missing"))

    assert raised.value.status_code == 404
    assert raised.value.code == "resource_missing"
    assert "No such subscription" in raised.value.message


def test_a_price_change_prorates_and_clears_a_pending_cancellation() -> None:
    fake = FakeStripe()
    created = fake.create_subscription(
        customer_id="cus_1",
        tenant_id="t-1",
        price_id=PRICE_BUSINESS,
        cancel_at_period_end=True,
    )

    updated = asyncio.run(
        _gateway(fake).update_subscription_price(
            created["id"],
            item_id="si_test_item_1",
            price_id=PRICE_BUSINESS,
            idempotency_key="plan-key",
        )
    )

    pairs = dict(
        fake.requests_to("POST", f"/v1/subscriptions/{created['id']}")[0]["pairs"]
    )
    assert pairs["items[0][id]"] == "si_test_item_1"
    assert pairs["items[0][price]"] == PRICE_BUSINESS
    assert pairs["proration_behavior"] == "create_prorations"
    assert pairs["cancel_at_period_end"] == "false"
    assert updated["cancel_at_period_end"] is False


def test_cancellation_at_period_end_is_sent_as_a_flag() -> None:
    fake = FakeStripe()
    created = fake.create_subscription(
        customer_id="cus_1", tenant_id="t-1", price_id=PRICE_BUSINESS
    )

    updated = asyncio.run(
        _gateway(fake).cancel_at_period_end(created["id"], idempotency_key="cancel-key")
    )

    assert dict(fake.requests[-1]["pairs"]) == {"cancel_at_period_end": "true"}
    assert updated["cancel_at_period_end"] is True


def test_a_billing_portal_session_returns_its_url() -> None:
    fake = FakeStripe()

    url = asyncio.run(
        _gateway(fake).create_portal_session(
            customer_id="cus_1", return_url="https://app.example.com/b"
        )
    )

    assert url == "https://billing.stripe.test/p/session"
    assert dict(fake.requests[-1]["pairs"]) == {
        "customer": "cus_1",
        "return_url": "https://app.example.com/b",
    }


def test_a_subscription_id_is_quoted_in_the_path() -> None:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.raw_path)
        return httpx.Response(200, json={"id": "sub_x"})

    gateway = StripeGateway(TEST_SECRET_KEY, transport=httpx.MockTransport(handler))
    asyncio.run(gateway.retrieve_subscription("sub_1/extra?x=1"))

    assert seen == [b"/v1/subscriptions/sub_1%2Fextra%3Fx%3D1"]


@pytest.mark.parametrize(
    ("body", "expected_message"),
    [
        (
            {"error": {"message": "Your card was declined.", "code": "card_declined"}},
            "Your card was declined.",
        ),
        ({"error": {"message": ""}}, "Stripe returned HTTP 402."),
        ({"error": "not an object"}, "Stripe returned HTTP 402."),
        ({"unexpected": True}, "Stripe returned HTTP 402."),
    ],
)
def test_an_error_body_is_turned_into_a_stripe_error(body, expected_message) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(402, json=body)

    gateway = StripeGateway(TEST_SECRET_KEY, transport=httpx.MockTransport(handler))

    with pytest.raises(StripeError) as raised:
        asyncio.run(
            gateway.create_portal_session(
                customer_id="cus_1", return_url="https://x.example.com"
            )
        )

    assert raised.value.status_code == 402
    assert raised.value.message == expected_message


def test_a_non_json_error_body_still_reports_the_status() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, content=b"<html>bad gateway</html>")

    gateway = StripeGateway(TEST_SECRET_KEY, transport=httpx.MockTransport(handler))

    with pytest.raises(StripeError) as raised:
        asyncio.run(gateway.retrieve_subscription("sub_1"))

    assert raised.value.status_code == 502
    assert raised.value.message == "Stripe returned HTTP 502."
    assert raised.value.code is None


def test_a_non_object_success_body_is_treated_as_empty() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=["not", "an", "object"])

    gateway = StripeGateway(TEST_SECRET_KEY, transport=httpx.MockTransport(handler))

    assert asyncio.run(gateway.retrieve_subscription("sub_1")) == {}


def test_a_network_failure_is_reported_as_unavailable() -> None:
    fake = FakeStripe()
    fake.unreachable = True

    with pytest.raises(StripeUnavailable):
        asyncio.run(_gateway(fake).retrieve_subscription("sub_1"))
