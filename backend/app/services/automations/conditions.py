"""Condition checks. A rule fires only when every one of its conditions holds.

Each condition names a field as "<entity>.<field>" and compares it with a value. Text comparisons
ignore case and surrounding spaces. A missing field fails every comparison except "is not set".
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any


def _present(value: Any) -> bool:
    return value is not None and value != "" and value != []


def _text(value: Any) -> str:
    return str(value).strip().casefold()


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _equal(actual: Any, expected: Any) -> bool:
    if not _present(actual):
        return False
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        number = _number(actual)
        return number is not None and number == float(expected)
    return _text(actual) == _text(expected)


def _holds(condition: Mapping[str, Any], entities: Mapping[str, Mapping[str, Any] | None]) -> bool:
    entity, _, field = condition["field"].partition(".")
    actual = (entities.get(entity) or {}).get(field)
    operator = condition["operator"]
    expected = condition.get("value")

    if operator == "is_set":
        return _present(actual)
    if operator == "is_not_set":
        return not _present(actual)
    if operator == "eq":
        return _equal(actual, expected)
    if operator == "neq":
        return not _equal(actual, expected)
    if operator == "contains":
        if isinstance(actual, (list, tuple)):
            return any(_text(item) == _text(expected) for item in actual)
        return _present(actual) and _text(expected) in _text(actual)

    number = _number(actual)
    bound = _number(expected)
    if number is None or bound is None:
        return False
    if operator == "gt":
        return number > bound
    if operator == "gte":
        return number >= bound
    if operator == "lt":
        return number < bound
    if operator == "lte":
        return number <= bound
    raise ValueError(f"Unknown operator: {operator}")


def conditions_match(
    conditions: Sequence[Mapping[str, Any]],
    entities: Mapping[str, Mapping[str, Any] | None],
) -> bool:
    """True when every condition holds. An empty list always holds."""
    return all(_holds(condition, entities) for condition in conditions)
