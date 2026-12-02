"""Explainable, rule-based lead scoring.

Each rule adds a fixed number of points when the lead has the matching information. The
points of all rules add up to 100 at most, and every point awarded is listed with the rule
that gave it, so a salesperson can see why a lead scored what it did. A person can override
the rule score; the override is stored separately and never recalculated away.
"""

from __future__ import annotations

from typing import Optional

HIGH_INTENT_SOURCES = frozenset({"referral", "website_form", "demo_request"})

# (rule key, points, explanation)
RULES: tuple[tuple[str, int, str], ...] = (
    ("email", 30, "Has an email address"),
    ("phone", 25, "Has a phone number"),
    ("company", 15, "Company name given"),
    ("high_intent_source", 20, "High-intent source"),
    ("last_name", 10, "Last name given"),
)

MAX_SCORE = sum(points for _, points, _ in RULES)


def _present(value: Optional[str]) -> bool:
    return bool(value and value.strip())


def score_lead(
    *,
    email: Optional[str],
    phone: Optional[str],
    company_name: Optional[str],
    source: Optional[str],
    last_name: Optional[str],
) -> tuple[int, list[dict]]:
    """Return (score, factors). Each factor is {"rule": explanation, "points": n}."""
    matched = {
        "email": _present(email),
        "phone": _present(phone),
        "company": _present(company_name),
        "high_intent_source": bool(source and source.strip().lower() in HIGH_INTENT_SOURCES),
        "last_name": _present(last_name),
    }
    factors = [
        {"rule": explanation, "points": points}
        for key, points, explanation in RULES
        if matched[key]
    ]
    return sum(f["points"] for f in factors), factors
