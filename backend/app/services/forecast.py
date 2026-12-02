"""Pipeline forecast arithmetic.

Definitions used for every forecast figure:
- open amount: sum of amount over deals whose status is open. A deal without an amount adds 0.
- weighted open amount: sum of amount * probability / 100 over open deals. probability is the
  stage probability in effect when the deal last changed stage (0 to 100).
- won and lost amounts: sums of amount over deals with status won or lost.
- win rate: won deals / (won deals + lost deals) * 100, or None when no deal has closed yet.

All money is Decimal and rounded half-up to cents. Only deals in one currency are summed; the
caller selects the currency and this module never mixes currencies.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Optional

from app.models.models import DealStatusEnum

CENT = Decimal("0.01")
PERCENT = Decimal("0.1")
HUNDRED = Decimal(100)


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def summarize(stages: list[dict], deals: Iterable) -> dict:
    """Return the forecast figures for deals that all share one currency.

    stages is the pipeline's ordered list of {key, name, probability}. deals are objects with
    stage_key, amount, probability and status attributes.
    """
    stage_names = {stage["key"]: stage["name"] for stage in stages}
    stage_order = [stage["key"] for stage in stages]

    open_count = won_count = lost_count = 0
    open_amount = Decimal(0)
    weighted = Decimal(0)
    won_amount = Decimal(0)
    lost_amount = Decimal(0)
    per_stage: dict[str, dict] = {key: {"count": 0, "amount": Decimal(0), "weighted": Decimal(0)} for key in stage_order}

    for deal in deals:
        amount = Decimal(deal.amount) if deal.amount is not None else Decimal(0)
        if deal.status == DealStatusEnum.OPEN:
            open_count += 1
            open_amount += amount
            deal_weighted = amount * Decimal(deal.probability) / HUNDRED
            weighted += deal_weighted
            bucket = per_stage.get(deal.stage_key)
            if bucket is not None:
                bucket["count"] += 1
                bucket["amount"] += amount
                bucket["weighted"] += deal_weighted
        elif deal.status == DealStatusEnum.WON:
            won_count += 1
            won_amount += amount
        elif deal.status == DealStatusEnum.LOST:
            lost_count += 1
            lost_amount += amount

    closed = won_count + lost_count
    win_rate = (Decimal(won_count) / Decimal(closed) * HUNDRED).quantize(PERCENT, rounding=ROUND_HALF_UP) if closed else None

    return {
        "open_deals": open_count,
        "open_amount": _money(open_amount),
        "weighted_open_amount": _money(weighted),
        "won_deals": won_count,
        "won_amount": _money(won_amount),
        "lost_deals": lost_count,
        "lost_amount": _money(lost_amount),
        "win_rate_percent": win_rate,
        "by_stage": [
            {
                "stage_key": key,
                "stage_name": stage_names[key],
                "open_deals": per_stage[key]["count"],
                "amount": _money(per_stage[key]["amount"]),
                "weighted_amount": _money(per_stage[key]["weighted"]),
            }
            for key in stage_order
        ],
    }


def distinct_currencies(deals: Iterable) -> set[str]:
    return {deal.currency for deal in deals}


def stage_probability(stages: list[dict], stage_key: str) -> Optional[int]:
    for stage in stages:
        if stage["key"] == stage_key:
            return int(stage["probability"])
    return None
