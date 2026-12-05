"""The plan catalogue: prices, limits, features, the price-id mapping, and the pricing endpoint."""

import dataclasses

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.services.billing.plans import (
    ALL_FEATURES,
    BUSINESS,
    ENTERPRISE,
    FEATURE_OUTBOUND_CALLS,
    PLAN_ORDER,
    PLANS,
    PROFESSIONAL,
    STARTER,
    UnknownPlanError,
    get_plan,
    plan_for_price_id,
    stripe_price_id,
)
from tests.billing_fakes import PRICE_BUSINESS, PRICE_PROFESSIONAL, install
from tests.support import Seed


def test_the_catalogue_lists_four_plans_in_upgrade_order() -> None:
    assert PLAN_ORDER == (STARTER, PROFESSIONAL, BUSINESS, ENTERPRISE)
    assert set(PLANS) == set(PLAN_ORDER)


def test_starter_is_free_and_not_sold_through_checkout() -> None:
    starter = get_plan(STARTER)

    assert starter.monthly_price_cents == 0
    assert starter.self_serve is False
    assert starter.features == frozenset()
    assert stripe_price_id(starter) == ""


def test_enterprise_has_no_usage_caps() -> None:
    enterprise = get_plan(ENTERPRISE)

    assert enterprise.calls_per_month is None
    assert enterprise.minutes_per_month is None
    assert enterprise.seats is None
    assert enterprise.sms_per_month is None
    assert enterprise.storage_gb is None
    assert enterprise.features == ALL_FEATURES


def test_paid_plans_grow_their_allowances_in_order() -> None:
    starter, professional, business = (
        get_plan(key) for key in (STARTER, PROFESSIONAL, BUSINESS)
    )

    assert (
        starter.calls_per_month
        < professional.calls_per_month
        < business.calls_per_month
    )
    assert (
        starter.minutes_per_month
        < professional.minutes_per_month
        < business.minutes_per_month
    )
    assert starter.seats < professional.seats < business.seats
    assert professional.has_feature(FEATURE_OUTBOUND_CALLS)
    assert not starter.has_feature(FEATURE_OUTBOUND_CALLS)


def test_an_unknown_plan_key_is_refused() -> None:
    with pytest.raises(UnknownPlanError):
        get_plan("platinum")


def test_a_paid_plan_is_self_serve_only_when_its_price_is_configured(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "STRIPE_PRICE_PROFESSIONAL", "")
    assert get_plan(PROFESSIONAL).self_serve is True
    assert stripe_price_id(get_plan(PROFESSIONAL)) == ""

    monkeypatch.setattr(settings, "STRIPE_PRICE_PROFESSIONAL", "  price_pro  ")
    assert stripe_price_id(get_plan(PROFESSIONAL)) == "price_pro"


def test_a_stripe_price_maps_back_to_its_plan(monkeypatch) -> None:
    monkeypatch.setattr(settings, "STRIPE_PRICE_PROFESSIONAL", PRICE_PROFESSIONAL)
    monkeypatch.setattr(settings, "STRIPE_PRICE_BUSINESS", PRICE_BUSINESS)
    monkeypatch.setattr(settings, "STRIPE_PRICE_ENTERPRISE", "")

    assert plan_for_price_id(PRICE_BUSINESS).key == BUSINESS
    assert plan_for_price_id(PRICE_PROFESSIONAL).key == PROFESSIONAL
    assert plan_for_price_id("price_unknown") is None
    assert plan_for_price_id("") is None


def test_the_pricing_endpoint_reports_limits_and_that_billing_is_not_configured(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-plans-off")

    body = client.get(
        "/api/v1/billing/plans", headers=Seed.headers(owner["access_token"])
    ).json()

    assert body["current_plan"] == "starter"
    assert body["billing_configured"] is False
    assert [plan["key"] for plan in body["plans"]] == list(PLAN_ORDER)
    professional = next(plan for plan in body["plans"] if plan["key"] == PROFESSIONAL)
    assert professional["available"] is False
    assert professional["features"] == sorted(get_plan(PROFESSIONAL).features)
    assert professional["monthly_price_cents"] == 14_900
    enterprise = next(plan for plan in body["plans"] if plan["key"] == ENTERPRISE)
    assert enterprise["calls_per_month"] is None


def test_the_pricing_endpoint_marks_paid_plans_available_once_stripe_is_set_up(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    install(monkeypatch)
    owner = seed.owner("acme-plans-on")

    body = client.get(
        "/api/v1/billing/plans", headers=Seed.headers(owner["access_token"])
    ).json()

    assert body["billing_configured"] is True
    by_key = {plan["key"]: plan for plan in body["plans"]}
    assert by_key[PROFESSIONAL]["available"] is True
    assert by_key[BUSINESS]["available"] is True
    assert by_key[STARTER]["available"] is False


def test_any_member_can_read_the_pricing(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-plans-reader")
    receptionist = seed.login(
        seed.member(owner["tenant_id"], "receptionist", "acme-plans-reader")
    )

    response = client.get("/api/v1/billing/plans", headers=Seed.headers(receptionist))

    assert response.status_code == 200


def test_the_pricing_endpoint_needs_a_login(client: TestClient) -> None:
    assert client.get("/api/v1/billing/plans").status_code == 401


def test_a_plan_copy_with_changed_limits_is_what_the_endpoint_reads(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("acme-plans-copy")
    monkeypatch.setitem(
        PLANS, PROFESSIONAL, dataclasses.replace(PLANS[PROFESSIONAL], seats=99)
    )

    body = client.get(
        "/api/v1/billing/plans", headers=Seed.headers(owner["access_token"])
    ).json()

    assert (
        next(plan for plan in body["plans"] if plan["key"] == PROFESSIONAL)["seats"]
        == 99
    )
