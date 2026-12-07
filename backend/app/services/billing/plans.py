"""The subscription plan catalogue: prices, usage limits and feature access.

Prices and limits are code, reviewed like any other change. Stripe price ids come from settings,
so the same catalogue runs against test and live accounts. A limit of None means unlimited.
Starter is the free plan: it has no Stripe price and is the plan a workspace has with no subscription.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.config import settings

FEATURE_OUTBOUND_CALLS = "outbound_calls"
FEATURE_CALL_RECORDING = "call_recording"
FEATURE_KNOWLEDGE_BASE = "knowledge_base"
FEATURE_MESSAGING = "messaging"
FEATURE_CRM = "crm"
ALL_FEATURES: frozenset[str] = frozenset(
    {
        FEATURE_OUTBOUND_CALLS,
        FEATURE_CALL_RECORDING,
        FEATURE_KNOWLEDGE_BASE,
        FEATURE_MESSAGING,
        FEATURE_CRM,
    }
)

STARTER = "starter"
PROFESSIONAL = "professional"
BUSINESS = "business"
ENTERPRISE = "enterprise"
DEFAULT_PLAN = STARTER


class UnknownPlanError(LookupError):
    """No plan with this key exists in the catalogue."""


@dataclass(frozen=True)
class Plan:
    key: str
    name: str
    monthly_price_cents: int
    currency: str
    calls_per_month: int | None
    minutes_per_month: int | None
    seats: int | None
    sms_per_month: int | None
    storage_gb: float | None
    features: frozenset[str]
    # Name of the settings attribute holding this plan's Stripe price id. None for the free plan.
    price_setting: str | None

    @property
    def self_serve(self) -> bool:
        """A paid plan a workspace can buy through Stripe Checkout."""
        return self.price_setting is not None

    def has_feature(self, feature: str) -> bool:
        return feature in self.features


PLANS: dict[str, Plan] = {
    STARTER: Plan(
        key=STARTER,
        name="Starter",
        monthly_price_cents=0,
        currency="usd",
        calls_per_month=500,
        minutes_per_month=1_500,
        seats=3,
        sms_per_month=100,
        storage_gb=1.0,
        features=frozenset(),
        price_setting=None,
    ),
    PROFESSIONAL: Plan(
        key=PROFESSIONAL,
        name="Professional",
        monthly_price_cents=14_900,
        currency="usd",
        calls_per_month=3_000,
        minutes_per_month=12_000,
        seats=10,
        sms_per_month=2_000,
        storage_gb=10.0,
        features=frozenset(
            {
                FEATURE_OUTBOUND_CALLS,
                FEATURE_CALL_RECORDING,
                FEATURE_KNOWLEDGE_BASE,
                FEATURE_MESSAGING,
            }
        ),
        price_setting="STRIPE_PRICE_PROFESSIONAL",
    ),
    BUSINESS: Plan(
        key=BUSINESS,
        name="Business",
        monthly_price_cents=49_900,
        currency="usd",
        calls_per_month=15_000,
        minutes_per_month=60_000,
        seats=50,
        sms_per_month=10_000,
        storage_gb=50.0,
        features=ALL_FEATURES,
        price_setting="STRIPE_PRICE_BUSINESS",
    ),
    ENTERPRISE: Plan(
        key=ENTERPRISE,
        name="Enterprise",
        monthly_price_cents=199_900,
        currency="usd",
        calls_per_month=None,
        minutes_per_month=None,
        seats=None,
        sms_per_month=None,
        storage_gb=None,
        features=ALL_FEATURES,
        price_setting="STRIPE_PRICE_ENTERPRISE",
    ),
}

PLAN_ORDER: tuple[str, ...] = (STARTER, PROFESSIONAL, BUSINESS, ENTERPRISE)


def get_plan(key: str) -> Plan:
    try:
        return PLANS[key]
    except KeyError as exc:
        raise UnknownPlanError(key) from exc


def stripe_price_id(plan: Plan) -> str:
    """The configured Stripe price id for a paid plan, or an empty string when none is set."""
    if plan.price_setting is None:
        return ""
    return str(getattr(settings, plan.price_setting) or "").strip()


def plan_for_price_id(price_id: str) -> Plan | None:
    """The paid plan that a Stripe price belongs to, or None for a price this catalogue does not know."""
    if not price_id:
        return None
    for key in PLAN_ORDER:
        plan = PLANS[key]
        if plan.self_serve and stripe_price_id(plan) == price_id:
            return plan
    return None
