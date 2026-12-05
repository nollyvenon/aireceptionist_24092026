"""A client for the Stripe REST API, pinned to one API version.

It makes only the calls the platform needs. Every request uses the platform's secret key, and every
write carries an idempotency key, so a retried request cannot charge or change anything twice.
The transport is injectable, so tests run the same code path against a fake Stripe.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote, urlencode

import httpx

from app.config import settings

STRIPE_API_BASE = "https://api.stripe.com/v1"
# Pinned so the subscription shape (current_period_start/end on the subscription) does not change under us.
STRIPE_API_VERSION = "2024-06-20"
REQUEST_TIMEOUT_SECONDS = 15.0

# Secret keys only. Restricted keys (rk_) are rejected, matching the workspace provider catalogue.
_SECRET_KEY_PATTERN = re.compile(r"sk_(test|live)_[A-Za-z0-9]{16,}")


class BillingNotConfigured(RuntimeError):
    """The platform Stripe account is not set up, so billing cannot be used yet."""


class StripeError(Exception):
    """Stripe answered with an error. The message is Stripe's own text and is for logs, not for clients."""

    def __init__(self, status_code: int, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.code = code


class StripeUnavailable(Exception):
    """Stripe could not be reached (network failure or timeout)."""


def encode_form(params: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Flatten nested parameters into Stripe's bracket notation, for example items[0][price]."""
    pairs: list[tuple[str, str]] = []

    def walk(name: str, value: Any) -> None:
        if value is None:
            return
        if isinstance(value, Mapping):
            for key, inner in value.items():
                walk(f"{name}[{key}]", inner)
        elif isinstance(value, (list, tuple)):
            for index, inner in enumerate(value):
                walk(f"{name}[{index}]", inner)
        elif isinstance(value, bool):
            pairs.append((name, "true" if value else "false"))
        else:
            pairs.append((name, str(value)))

    for key, value in params.items():
        walk(key, value)
    return pairs


def is_usable_secret_key(secret_key: str) -> bool:
    return _SECRET_KEY_PATTERN.fullmatch(secret_key.strip()) is not None


class StripeGateway:
    def __init__(
        self, secret_key: str, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        if not is_usable_secret_key(secret_key):
            raise BillingNotConfigured(
                "The Stripe secret key is missing or is not a secret key."
            )
        self._secret_key = secret_key.strip()
        self._transport = transport

    async def _call(
        self,
        method: str,
        path: str,
        params: Mapping[str, Any] | None = None,
        *,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self._secret_key}",
            "Stripe-Version": STRIPE_API_VERSION,
        }
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        content: bytes | None = None
        if params is not None:
            # Stripe takes bracket-encoded pairs (items[0][price]=...) as an urlencoded body. An async client
            # needs the body as bytes; a list of pairs would be read as a synchronous stream and refused.
            content = urlencode(encode_form(params)).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        try:
            async with httpx.AsyncClient(
                transport=self._transport,
                timeout=REQUEST_TIMEOUT_SECONDS,
                follow_redirects=False,
            ) as client:
                response = await client.request(
                    method, f"{STRIPE_API_BASE}{path}", headers=headers, content=content
                )
        except httpx.HTTPError as exc:
            raise StripeUnavailable("Stripe could not be reached.") from exc

        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        if response.status_code >= 400:
            error = body.get("error") if isinstance(body.get("error"), dict) else {}
            raise StripeError(
                response.status_code,
                str(
                    error.get("message")
                    or f"Stripe returned HTTP {response.status_code}."
                ),
                str(error["code"]) if error.get("code") else None,
            )
        return body

    async def create_customer(
        self, *, email: str, name: str, tenant_id: str, idempotency_key: str
    ) -> str:
        body = await self._call(
            "POST",
            "/customers",
            {"email": email, "name": name, "metadata": {"tenant_id": tenant_id}},
            idempotency_key=idempotency_key,
        )
        return str(body["id"])

    async def create_checkout_session(
        self,
        *,
        customer_id: str,
        price_id: str,
        tenant_id: str,
        plan_key: str,
        success_url: str,
        cancel_url: str,
        idempotency_key: str,
    ) -> str:
        """A hosted Checkout page for a new subscription. Returns the URL the browser must open."""
        metadata = {"tenant_id": tenant_id, "plan": plan_key}
        body = await self._call(
            "POST",
            "/checkout/sessions",
            {
                "mode": "subscription",
                "customer": customer_id,
                "client_reference_id": tenant_id,
                "line_items": [{"price": price_id, "quantity": 1}],
                "success_url": success_url,
                "cancel_url": cancel_url,
                "metadata": metadata,
                "subscription_data": {"metadata": metadata},
            },
            idempotency_key=idempotency_key,
        )
        return str(body["url"])

    async def retrieve_subscription(self, subscription_id: str) -> dict[str, Any]:
        return await self._call(
            "GET", f"/subscriptions/{quote(subscription_id, safe='')}"
        )

    async def update_subscription_price(
        self, subscription_id: str, *, item_id: str, price_id: str, idempotency_key: str
    ) -> dict[str, Any]:
        """Move the subscription to another price, prorating the change within the current period.

        Choosing a paid plan is an explicit decision, so a cancellation scheduled earlier is cleared here.
        """
        return await self._call(
            "POST",
            f"/subscriptions/{quote(subscription_id, safe='')}",
            {
                "items": [{"id": item_id, "price": price_id}],
                "proration_behavior": "create_prorations",
                "cancel_at_period_end": False,
            },
            idempotency_key=idempotency_key,
        )

    async def cancel_at_period_end(
        self, subscription_id: str, *, idempotency_key: str
    ) -> dict[str, Any]:
        return await self._call(
            "POST",
            f"/subscriptions/{quote(subscription_id, safe='')}",
            {"cancel_at_period_end": True},
            idempotency_key=idempotency_key,
        )

    async def create_portal_session(self, *, customer_id: str, return_url: str) -> str:
        """The Stripe-hosted billing portal, where a workspace updates its payment method and invoices."""
        body = await self._call(
            "POST",
            "/billing_portal/sessions",
            {"customer": customer_id, "return_url": return_url},
        )
        return str(body["url"])


def platform_gateway(
    transport: httpx.AsyncBaseTransport | None = None,
) -> StripeGateway:
    """The client for VoiceDesk's own Stripe account, from settings. Raises BillingNotConfigured when unset."""
    return StripeGateway(settings.STRIPE_SECRET_KEY, transport=transport)
