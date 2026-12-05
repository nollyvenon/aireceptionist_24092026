"""A fake Stripe REST API for the billing tests.

It answers the requests the platform makes, in the shapes Stripe returns, and records each request so
tests can check the form fields, the pinned API version and the idempotency key that were sent. The
platform's real gateway code runs against it through httpx.MockTransport, so no test stubs the client.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any
from urllib.parse import parse_qsl

import httpx
import pytest

from app.config import settings
from app.services.billing import service
from app.services.billing.stripe_gateway import StripeGateway

TEST_SECRET_KEY = "sk_test_" + "a" * 24
WEBHOOK_SECRET = "whsec_test_" + "w" * 32
PRICE_PROFESSIONAL = "price_professional_test"
PRICE_BUSINESS = "price_business_test"
PRICE_ENTERPRISE = "price_enterprise_test"
UNIT_AMOUNTS = {
    PRICE_PROFESSIONAL: 14900,
    PRICE_BUSINESS: 49900,
    PRICE_ENTERPRISE: 199900,
}


def _pairs_under(pairs: list[tuple[str, str]], prefix: str) -> dict[str, str]:
    """The fields nested under prefix, for example metadata[tenant_id] -> {"tenant_id": ...}."""
    found: dict[str, str] = {}
    for key, value in pairs:
        if key.startswith(prefix + "[") and key.endswith("]"):
            found[key[len(prefix) + 1 : -1]] = value
    return found


def _field(pairs: list[tuple[str, str]], key: str) -> str | None:
    for name, value in pairs:
        if name == key:
            return value
    return None


class FakeStripe:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.customers: dict[str, dict[str, Any]] = {}
        self.sessions: dict[str, dict[str, Any]] = {}
        self.subscriptions: dict[str, dict[str, Any]] = {}
        self.queued_errors: list[tuple[int, dict[str, Any]]] = []
        self.unreachable = False
        self._counter = 0

    def _id(self, prefix: str) -> str:
        self._counter += 1
        return f"{prefix}_test_{self._counter:06d}"

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def fail_next(self, status: int, message: str, code: str | None = None) -> None:
        error: dict[str, Any] = {"message": message}
        if code:
            error["code"] = code
        self.queued_errors.append((status, {"error": error}))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        if self.unreachable:
            raise httpx.ConnectError("network down", request=request)
        pairs = [
            (k, v)
            for k, v in parse_qsl(
                request.content.decode("utf-8"), keep_blank_values=True
            )
        ]
        self.requests.append(
            {
                "method": request.method,
                "path": request.url.path,
                "pairs": pairs,
                "auth": request.headers.get("Authorization"),
                "version": request.headers.get("Stripe-Version"),
                "idempotency_key": request.headers.get("Idempotency-Key"),
            }
        )
        if self.queued_errors:
            status, body = self.queued_errors.pop(0)
            return httpx.Response(status, json=body)
        if not request.headers.get("Authorization", "").startswith("Bearer sk_"):
            return httpx.Response(
                401, json={"error": {"message": "Invalid API Key provided."}}
            )

        path = request.url.path
        if request.method == "POST" and path == "/v1/customers":
            customer_id = self._id("cus")
            customer = {
                "id": customer_id,
                "object": "customer",
                "email": _field(pairs, "email"),
                "name": _field(pairs, "name"),
                "metadata": _pairs_under(pairs, "metadata"),
            }
            self.customers[customer_id] = customer
            return httpx.Response(200, json=customer)

        if request.method == "POST" and path == "/v1/checkout/sessions":
            session_id = self._id("cs")
            metadata = _pairs_under(pairs, "metadata")
            price_id = _field(pairs, "line_items[0][price]")
            session = {
                "id": session_id,
                "object": "checkout.session",
                "mode": _field(pairs, "mode"),
                "customer": _field(pairs, "customer"),
                "client_reference_id": _field(pairs, "client_reference_id"),
                "metadata": metadata,
                "price": price_id,
                "url": f"https://checkout.stripe.test/pay/{session_id}",
            }
            self.sessions[session_id] = session
            return httpx.Response(200, json=session)

        if request.method == "POST" and path == "/v1/billing_portal/sessions":
            return httpx.Response(
                200,
                json={
                    "id": self._id("bps"),
                    "object": "billing_portal.session",
                    "url": "https://billing.stripe.test/p/session",
                },
            )

        if path.startswith("/v1/subscriptions/"):
            subscription_id = path.rsplit("/", 1)[-1]
            subscription = self.subscriptions.get(subscription_id)
            if subscription is None:
                return httpx.Response(
                    404,
                    json={
                        "error": {
                            "message": f"No such subscription: '{subscription_id}'",
                            "code": "resource_missing",
                        }
                    },
                )
            if request.method == "GET":
                return httpx.Response(200, json=subscription)
            if request.method == "POST":
                return httpx.Response(
                    200, json=self._update_subscription(subscription, pairs)
                )

        return httpx.Response(
            404, json={"error": {"message": f"Unknown route {request.method} {path}"}}
        )

    def _update_subscription(
        self, subscription: dict[str, Any], pairs: list[tuple[str, str]]
    ) -> dict[str, Any]:
        new_price = _field(pairs, "items[0][price]")
        if new_price is not None:
            item = subscription["items"]["data"][0]
            item["price"] = {
                "id": new_price,
                "unit_amount": UNIT_AMOUNTS[new_price],
                "currency": "usd",
            }
        cancel = _field(pairs, "cancel_at_period_end")
        if cancel is not None:
            subscription["cancel_at_period_end"] = cancel == "true"
        return subscription

    def create_subscription(
        self,
        *,
        customer_id: str,
        tenant_id: str,
        price_id: str,
        status: str = "active",
        cancel_at_period_end: bool = False,
    ) -> dict[str, Any]:
        """A subscription as Stripe holds it, stored so later API calls can read and change it."""
        subscription_id = self._id("sub")
        start = int(time.time())
        subscription = subscription_object(
            subscription_id,
            customer=customer_id,
            tenant_id=tenant_id,
            price_id=price_id,
            status=status,
            cancel_at_period_end=cancel_at_period_end,
            period_start=start,
        )
        self.subscriptions[subscription_id] = subscription
        return subscription

    def requests_to(self, method: str, path: str) -> list[dict[str, Any]]:
        return [r for r in self.requests if r["method"] == method and r["path"] == path]


def subscription_object(
    subscription_id: str,
    *,
    customer: str,
    tenant_id: str,
    price_id: str,
    status: str = "active",
    cancel_at_period_end: bool = False,
    period_start: int | None = None,
    item_id: str = "si_test_item_1",
) -> dict[str, Any]:
    start = period_start if period_start is not None else int(time.time())
    return {
        "id": subscription_id,
        "object": "subscription",
        "customer": customer,
        "status": status,
        "cancel_at_period_end": cancel_at_period_end,
        "current_period_start": start,
        "current_period_end": start + 30 * 24 * 3600,
        "metadata": {"tenant_id": tenant_id, "plan": price_id},
        "items": {
            "object": "list",
            "data": [
                {
                    "id": item_id,
                    "object": "subscription_item",
                    "price": {
                        "id": price_id,
                        "unit_amount": UNIT_AMOUNTS[price_id],
                        "currency": "usd",
                    },
                }
            ],
        },
    }


def invoice_object(
    invoice_id: str,
    *,
    customer: str,
    status: str = "paid",
    amount: int = 14900,
    subscription: str | None = None,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    now = int(time.time())
    return {
        "id": invoice_id,
        "object": "invoice",
        "number": "VD-0001",
        "customer": customer,
        "status": status,
        "currency": "usd",
        "amount_due": amount,
        "amount_paid": amount if status == "paid" else 0,
        "period_start": now,
        "period_end": now + 30 * 24 * 3600,
        "created": now,
        "hosted_invoice_url": f"https://invoice.stripe.test/i/{invoice_id}",
        "invoice_pdf": f"https://pay.stripe.test/invoice/{invoice_id}/pdf",
        "subscription": subscription,
        "metadata": {"tenant_id": tenant_id} if tenant_id else {},
    }


def event_for(
    kind: str,
    obj: dict[str, Any],
    *,
    event_id: str | None = None,
    created: int | None = None,
    livemode: bool = False,
) -> dict[str, Any]:
    return {
        "id": event_id
        or f"evt_test_{hashlib.sha1((kind + str(obj.get('id'))).encode()).hexdigest()[:16]}",
        "object": "event",
        "type": kind,
        "created": created if created is not None else int(time.time()),
        "livemode": livemode,
        "data": {"object": obj},
    }


def sign(
    payload: bytes, secret: str = WEBHOOK_SECRET, timestamp: int | None = None
) -> str:
    """A Stripe-Signature header for a payload, as Stripe builds it."""
    stamp = str(timestamp if timestamp is not None else int(time.time()))
    digest = hmac.new(
        secret.encode("utf-8"), f"{stamp}.".encode("utf-8") + payload, hashlib.sha256
    ).hexdigest()
    return f"t={stamp},v1={digest}"


def post_event(
    client, event: dict[str, Any], *, secret: str = WEBHOOK_SECRET, headers_extra=None
):
    """Send a signed event to the webhook endpoint, the way Stripe does."""
    body = json.dumps(event).encode("utf-8")
    headers = {
        "Stripe-Signature": sign(body, secret),
        "Content-Type": "application/json",
    }
    if headers_extra:
        headers.update(headers_extra)
    return client.post("/api/v1/billing/webhooks/stripe", content=body, headers=headers)


def install(
    monkeypatch: pytest.MonkeyPatch,
    *,
    webhook_secret: str = WEBHOOK_SECRET,
    prices: bool = True,
) -> FakeStripe:
    """Point the platform at a fresh fake Stripe, with test keys and price ids, for one test."""
    fake = FakeStripe()
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", TEST_SECRET_KEY)
    monkeypatch.setattr(settings, "STRIPE_WEBHOOK_SECRET", webhook_secret)
    if prices:
        monkeypatch.setattr(settings, "STRIPE_PRICE_PROFESSIONAL", PRICE_PROFESSIONAL)
        monkeypatch.setattr(settings, "STRIPE_PRICE_BUSINESS", PRICE_BUSINESS)
        monkeypatch.setattr(settings, "STRIPE_PRICE_ENTERPRISE", PRICE_ENTERPRISE)
    else:
        monkeypatch.setattr(settings, "STRIPE_PRICE_PROFESSIONAL", "")
        monkeypatch.setattr(settings, "STRIPE_PRICE_BUSINESS", "")
        monkeypatch.setattr(settings, "STRIPE_PRICE_ENTERPRISE", "")
    transport = fake.transport()
    monkeypatch.setattr(
        service,
        "GATEWAY_FACTORY",
        lambda: StripeGateway(TEST_SECRET_KEY, transport=transport),
    )
    return fake
