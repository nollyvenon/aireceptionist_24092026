"""Stripe signature verification and event parsing: every refusal path, and the boundary of the tolerance."""

import json
import time

import pytest

from app.services.billing.webhooks import (
    SIGNATURE_TOLERANCE_SECONDS,
    MalformedEventError,
    WebhookSignatureError,
    parse_event,
    verify_signature,
)
from tests.billing_fakes import WEBHOOK_SECRET, sign

PAYLOAD = b'{"id":"evt_1","type":"invoice.paid","data":{"object":{"id":"in_1"}}}'


def test_a_valid_signature_inside_the_tolerance_is_accepted() -> None:
    now = int(time.time())

    verify_signature(PAYLOAD, sign(PAYLOAD, timestamp=now), WEBHOOK_SECRET, now=now)


def test_any_one_matching_v1_signature_is_enough_while_a_secret_rolls() -> None:
    now = int(time.time())
    current = sign(PAYLOAD, timestamp=now).split("v1=", 1)[1]

    verify_signature(
        PAYLOAD, f"t={now},v1={'0' * 64},v1={current}", WEBHOOK_SECRET, now=now
    )


def test_the_tolerance_boundary_is_inclusive_on_both_sides() -> None:
    now = int(time.time())
    verify_signature(
        PAYLOAD,
        sign(PAYLOAD, timestamp=now - SIGNATURE_TOLERANCE_SECONDS),
        WEBHOOK_SECRET,
        now=now,
    )
    verify_signature(
        PAYLOAD,
        sign(PAYLOAD, timestamp=now + SIGNATURE_TOLERANCE_SECONDS),
        WEBHOOK_SECRET,
        now=now,
    )


def test_a_replayed_stale_signature_is_refused() -> None:
    now = int(time.time())
    stale = sign(PAYLOAD, timestamp=now - SIGNATURE_TOLERANCE_SECONDS - 1)

    with pytest.raises(WebhookSignatureError, match="outside the tolerance"):
        verify_signature(PAYLOAD, stale, WEBHOOK_SECRET, now=now)


def test_a_signature_timestamp_far_in_the_future_is_refused() -> None:
    now = int(time.time())
    future = sign(PAYLOAD, timestamp=now + SIGNATURE_TOLERANCE_SECONDS + 1)

    with pytest.raises(WebhookSignatureError, match="outside the tolerance"):
        verify_signature(PAYLOAD, future, WEBHOOK_SECRET, now=now)


def test_a_signature_over_a_different_payload_is_refused() -> None:
    now = int(time.time())

    with pytest.raises(WebhookSignatureError, match="does not match"):
        verify_signature(
            PAYLOAD, sign(b'{"other":true}', timestamp=now), WEBHOOK_SECRET, now=now
        )


def test_a_signature_made_with_another_secret_is_refused() -> None:
    now = int(time.time())

    with pytest.raises(WebhookSignatureError, match="does not match"):
        verify_signature(
            PAYLOAD,
            sign(PAYLOAD, secret="whsec_someone_else_" + "z" * 20, timestamp=now),
            WEBHOOK_SECRET,
            now=now,
        )


@pytest.mark.parametrize(
    "header",
    [
        "",
        None,
        "garbage",
        "t=abc,v1=ff",
        "t=,v1=ff",
        "t=123",
        "v1=ff",
        "t=1700000000,v0=ff",
    ],
)
def test_a_missing_or_malformed_header_is_refused(header) -> None:
    with pytest.raises(WebhookSignatureError):
        verify_signature(PAYLOAD, header, WEBHOOK_SECRET, now=time.time())


def test_a_missing_signing_secret_refuses_every_signature() -> None:
    now = int(time.time())

    with pytest.raises(WebhookSignatureError, match="missing"):
        verify_signature(PAYLOAD, sign(PAYLOAD, timestamp=now), "", now=now)


def test_a_valid_stripe_event_is_parsed() -> None:
    event = parse_event(PAYLOAD)

    assert event["id"] == "evt_1"
    assert event["type"] == "invoice.paid"


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"[1, 2, 3]",
        b'"just a string"',
        json.dumps({"type": "invoice.paid", "data": {"object": {}}}).encode(),
        json.dumps({"id": "evt_1", "data": {"object": {}}}).encode(),
        json.dumps({"id": "evt_1", "type": "invoice.paid", "data": "nope"}).encode(),
        json.dumps(
            {"id": "evt_1", "type": "invoice.paid", "data": {"object": "nope"}}
        ).encode(),
        json.dumps({"id": 7, "type": "invoice.paid", "data": {"object": {}}}).encode(),
        b"\xff\xfe",
    ],
)
def test_a_body_that_is_not_a_stripe_event_is_refused(body: bytes) -> None:
    with pytest.raises(MalformedEventError):
        parse_event(body)
