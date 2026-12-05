"""Rule validation, merge fields, conditions and schedule slots, tested as pure functions."""

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.config import settings
from app.services.automations import catalog
from app.services.automations.conditions import conditions_match
from app.services.automations.rules import RuleValidationError, validate_definition
from app.services.automations.scheduler import next_fire_after
from app.services.automations.templates import format_value, placeholders, render


def _rule(**overrides) -> dict:
    base = {
        "trigger": "call.missed",
        "trigger_config": {},
        "conditions": [],
        "actions": [{"type": "create_task", "title": "Call back"}],
    }
    base.update(overrides)
    return base


def _errors(**overrides) -> list[str]:
    with pytest.raises(RuleValidationError) as excinfo:
        validate_definition(**_rule(**overrides))
    return excinfo.value.errors


def _joined(errors: list[str]) -> str:
    return " | ".join(errors)


# ---------- rule validation ----------

def test_a_valid_event_rule_is_returned_in_normalised_form() -> None:
    definition = validate_definition(
        **_rule(
            conditions=[{"field": "call.status", "operator": "eq", "value": "missed"}],
            actions=[{"type": "create_task", "title": "Call {{contact.first_name}}", "due_in_hours": 4}],
        )
    )
    assert definition.trigger == "call.missed"
    assert definition.trigger_config == {}
    assert definition.conditions == [{"field": "call.status", "operator": "eq", "value": "missed"}]
    assert definition.actions == [{"type": "create_task", "title": "Call {{contact.first_name}}", "due_in_hours": 4, "assign_to_owner": False}]


def test_an_unknown_trigger_is_refused_before_anything_else() -> None:
    errors = _errors(trigger="ticket.created")
    assert errors == ["Unknown trigger: ticket.created. Use one of: " + ", ".join(catalog.TRIGGERS)]


def test_a_disabled_module_blocks_the_trigger_and_the_actions_that_need_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "CRM_MODULE_ENABLED", False)
    monkeypatch.setattr(settings, "MESSAGING_MODULE_ENABLED", False)
    errors = _errors(
        trigger="lead.created",
        actions=[{"type": "send_sms", "body": "Hello"}],
    )
    assert "The CRM module is not enabled for this workspace" in errors
    assert "Action 1: The messaging module is not enabled for this workspace" in errors


def test_schedule_settings_are_checked_and_a_daily_rule_needs_a_time() -> None:
    errors = _errors(trigger="schedule.recurring", trigger_config={"frequency": "daily"})
    assert any("A daily rule needs a time" in error for error in errors)


def test_an_hourly_rule_takes_no_time_and_a_bad_time_is_refused() -> None:
    errors = _errors(trigger="schedule.recurring", trigger_config={"frequency": "hourly", "time": "09:00"})
    assert any("An hourly rule takes no time" in error for error in errors)
    errors = _errors(trigger="schedule.recurring", trigger_config={"frequency": "daily", "time": "25:00"})
    assert any(error.startswith("Schedule") for error in errors)


def test_an_event_trigger_takes_no_settings() -> None:
    assert "This trigger takes no settings" in _errors(trigger_config={"frequency": "hourly"})


def test_a_schedule_rule_normalises_its_segment() -> None:
    definition = validate_definition(
        trigger="schedule.recurring",
        trigger_config={"frequency": "daily", "time": "09:30", "segment": {"tag": "vip"}},
        conditions=[],
        actions=[{"type": "create_task", "title": "Review"}],
    )
    assert definition.trigger_config == {"frequency": "daily", "time": "09:30", "segment": {"tag": "vip", "lead_status": None}}


def test_a_condition_must_read_a_field_of_the_trigger_subject() -> None:
    errors = _errors(conditions=[{"field": "lead.status", "operator": "eq", "value": "new"}])
    assert "Condition 1: lead.status is not a field of this trigger. Use call.<field>" in errors


def test_a_condition_on_an_unknown_field_lists_the_valid_fields() -> None:
    errors = _joined(_errors(conditions=[{"field": "call.nope", "operator": "is_set"}]))
    assert "Unknown field call.nope. Use one of: call.status, call.direction, call.duration_seconds" in errors


def test_an_operator_must_suit_the_field_kind() -> None:
    errors = _joined(_errors(conditions=[{"field": "call.status", "operator": "gt", "value": 5}]))
    assert "'gt' does not apply to text fields" in errors


def test_value_rules_depend_on_the_operator() -> None:
    assert "Condition 1: This operator takes no value" in _errors(
        conditions=[{"field": "call.status", "operator": "is_set", "value": "x"}]
    )
    assert "Condition 1: A value is required for this operator" in _errors(
        conditions=[{"field": "call.status", "operator": "eq"}]
    )
    assert "Condition 1: A number is required for this field" in _errors(
        trigger="call.completed", conditions=[{"field": "call.duration_seconds", "operator": "gt", "value": "long"}]
    )
    assert "Condition 1: A text value is required for this field" in _errors(
        conditions=[{"field": "call.status", "operator": "eq", "value": "   "}]
    )


def test_a_numeric_value_is_accepted_for_a_number_field() -> None:
    definition = validate_definition(
        trigger="call.completed",
        trigger_config={},
        conditions=[{"field": "call.duration_seconds", "operator": "gte", "value": 60}],
        actions=[{"type": "create_task", "title": "Follow up"}],
    )
    assert definition.conditions[0]["value"] == 60


def test_a_bad_condition_shape_is_reported_by_position() -> None:
    errors = _errors(conditions=[{"field": "call.status", "operator": "between", "value": "x"}])
    assert any(error.startswith("Condition 1:") for error in errors)


def test_more_than_ten_conditions_are_refused() -> None:
    conditions = [{"field": "call.status", "operator": "is_set"} for _ in range(11)]
    assert "A rule takes at most 10 conditions" in _errors(conditions=conditions)


def test_a_rule_needs_at_least_one_action_and_at_most_ten() -> None:
    assert "A rule needs at least one action" in _errors(actions=[])
    many = [{"type": "create_task", "title": "Task"} for _ in range(11)]
    assert "A rule takes at most 10 actions" in _errors(actions=many)


def test_a_bad_action_is_reported_by_position() -> None:
    errors = _joined(_errors(actions=[{"type": "create_task", "title": "Ok"}, {"type": "launch_rocket"}]))
    assert "Action 2:" in errors


def test_merge_fields_must_exist_for_the_trigger() -> None:
    errors = _joined(_errors(actions=[{"type": "create_task", "title": "Hi {{contact.nickname}}"}]))
    assert "Unknown merge field {{contact.nickname}} in the task title" in errors
    assert "Use one of: call.from_number, call.to_number, contact.first_name" in errors


def test_a_contact_merge_field_is_allowed_on_every_trigger() -> None:
    definition = validate_definition(
        **_rule(actions=[{"type": "create_task", "title": "Hi {{ contact.first_name }}"}])
    )
    assert definition.actions[0]["title"] == "Hi {{ contact.first_name }}"


def test_assigning_to_the_owner_needs_a_trigger_with_an_owner() -> None:
    errors = _joined(_errors(actions=[{"type": "create_task", "title": "Task", "assign_to_owner": True}]))
    assert "Assigning to the owner needs a trigger whose subject has an owner" in errors


def test_a_task_cannot_name_both_a_user_and_the_owner() -> None:
    user_id = "11111111-1111-1111-1111-111111111111"
    errors = _joined(
        _errors(
            trigger="lead.created",
            actions=[{"type": "create_task", "title": "Task", "assign_to_owner": True, "assignee_user_id": user_id}],
        )
    )
    assert "not both" in errors


def test_updating_a_lead_needs_a_lead_trigger() -> None:
    errors = _joined(_errors(actions=[{"type": "update_field", "target": "lead", "field": "status", "value": "qualified"}]))
    assert "Updating a lead needs a trigger about a lead" in errors


def test_an_update_field_must_be_writable_with_an_allowed_value() -> None:
    errors = _joined(_errors(actions=[{"type": "update_field", "target": "contact", "field": "status", "value": "x"}]))
    assert "The status field cannot be updated on a contact" in errors
    errors = _joined(_errors(actions=[{"type": "update_field", "target": "contact", "field": "priority", "value": "urgent"}]))
    assert "urgent is not a value for priority. Use one of: high, medium, low" in errors


def test_a_lead_status_update_is_accepted_for_a_lead_trigger() -> None:
    definition = validate_definition(
        trigger="lead.created",
        trigger_config={},
        conditions=[],
        actions=[{"type": "update_field", "target": "lead", "field": "status", "value": "contacted"}],
    )
    assert definition.actions[0] == {"type": "update_field", "target": "lead", "field": "status", "value": "contacted"}


def test_a_notification_names_exactly_one_recipient() -> None:
    user_id = "11111111-1111-1111-1111-111111111111"
    assert "Choose one recipient: a staff member, or the owner of the subject" in _joined(
        _errors(actions=[{"type": "notify_user", "title": "Hi", "body": "There"}])
    )
    assert "Choose one recipient" in _joined(
        _errors(actions=[{"type": "notify_user", "user_id": user_id, "notify_owner": True, "title": "Hi", "body": "There"}])
    )


def test_notifying_the_owner_needs_a_trigger_with_an_owner() -> None:
    errors = _joined(_errors(actions=[{"type": "notify_user", "notify_owner": True, "title": "Hi", "body": "There"}]))
    assert "Notifying the owner needs a trigger whose subject has an owner" in errors


def test_a_blank_notification_title_is_refused() -> None:
    errors = _joined(_errors(actions=[{"type": "notify_user", "user_id": "11111111-1111-1111-1111-111111111111", "title": "  ", "body": "x"}]))
    assert "Action 1:" in errors


# ---------- merge fields ----------

def test_placeholders_are_found_in_order_and_duplicates_are_kept() -> None:
    assert placeholders("Hi {{ contact.first_name }}, {{contact.first_name}} and {{deal.title}}") == [
        "contact.first_name",
        "contact.first_name",
        "deal.title",
    ]


def test_render_fills_fields_and_blanks_missing_ones() -> None:
    text = "Hi {{contact.first_name}} from {{contact.company}}; {{lead.missing}}!"
    assert render(text, {"contact": {"first_name": "Ada"}, "lead": {}}) == "Hi Ada from ; !"
    assert render("{{contact.first_name}}", {"contact": None}) == ""


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, ""),
        (True, "yes"),
        (False, "no"),
        (Decimal("1500"), "1500.00"),
        (2.5, "2.5"),
        (["vip", "gold"], "vip, gold"),
        (7, "7"),
    ],
)
def test_values_are_formatted_for_messages(value, expected: str) -> None:
    assert format_value(value) == expected


# ---------- conditions ----------

ENTITIES = {
    "call": {"status": "missed", "duration_seconds": 42, "direction": "inbound"},
    "contact": {"tags": ["vip", "Gold"], "lead_score": 80, "priority": None},
    "deal": {"amount": "1500.00", "stage_key": "negotiation"},
}


@pytest.mark.parametrize(
    ("condition", "expected"),
    [
        ({"field": "call.status", "operator": "eq", "value": "MISSED"}, True),
        ({"field": "call.status", "operator": "neq", "value": "missed"}, False),
        ({"field": "call.status", "operator": "contains", "value": "mis"}, True),
        ({"field": "call.duration_seconds", "operator": "gt", "value": 40}, True),
        ({"field": "call.duration_seconds", "operator": "gte", "value": 42}, True),
        ({"field": "call.duration_seconds", "operator": "lt", "value": 42}, False),
        ({"field": "call.duration_seconds", "operator": "lte", "value": 42}, True),
        ({"field": "call.duration_seconds", "operator": "eq", "value": 42}, True),
        ({"field": "call.duration_seconds", "operator": "neq", "value": 42}, False),
        ({"field": "call.direction", "operator": "is_set"}, True),
        ({"field": "call.direction", "operator": "is_not_set"}, False),
        ({"field": "contact.priority", "operator": "is_not_set"}, True),
        ({"field": "contact.tags", "operator": "contains", "value": "gold"}, True),
        ({"field": "contact.tags", "operator": "contains", "value": "silver"}, False),
        ({"field": "contact.tags", "operator": "is_set"}, True),
        ({"field": "deal.amount", "operator": "gte", "value": 1000}, True),
        ({"field": "deal.amount", "operator": "eq", "value": 1500}, True),
        ({"field": "deal.amount", "operator": "eq", "value": "not-a-number"}, False),
        ({"field": "call.status", "operator": "neq", "value": "completed"}, True),
        ({"field": "call.missing", "operator": "gt", "value": 1}, False),
        ({"field": "call.missing", "operator": "neq", "value": 1}, True),
        ({"field": "nowhere.field", "operator": "eq", "value": "x"}, False),
        ({"field": "contact.lead_score", "operator": "lt", "value": "x"}, False),
        ({"field": "contact.priority", "operator": "contains", "value": "h"}, False),
        ({"field": "call.status", "operator": "contains", "value": "x"}, False),
        ({"field": "contact.priority", "operator": "gt", "value": 1}, False),
    ],
)
def test_each_operator_compares_the_way_the_builder_describes(condition: dict, expected: bool) -> None:
    assert conditions_match([condition], ENTITIES) is expected


def test_an_empty_condition_list_always_holds_and_all_must_hold() -> None:
    assert conditions_match([], ENTITIES) is True
    assert conditions_match(
        [
            {"field": "call.status", "operator": "eq", "value": "missed"},
            {"field": "call.status", "operator": "eq", "value": "completed"},
        ],
        ENTITIES,
    ) is False


# ---------- schedule slots ----------

def test_an_hourly_slot_is_the_next_top_of_the_hour() -> None:
    assert next_fire_after({"frequency": "hourly"}, datetime(2026, 5, 1, 10, 30), "UTC") == datetime(2026, 5, 1, 11, 0)
    # Exactly on the hour, the next slot is an hour later, never the same moment.
    assert next_fire_after({"frequency": "hourly"}, datetime(2026, 5, 1, 10, 0), "UTC") == datetime(2026, 5, 1, 11, 0)


def test_a_daily_slot_follows_the_tenant_clock() -> None:
    config = {"frequency": "daily", "time": "09:00"}
    slot = next_fire_after(config, datetime(2026, 5, 1, 6, 0), "America/New_York")
    local = slot.replace(tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo("America/New_York"))
    assert (local.hour, local.minute) == (9, 0)
    assert local.date().isoformat() == "2026-05-01"


def test_a_daily_slot_already_passed_today_moves_to_tomorrow() -> None:
    config = {"frequency": "daily", "time": "09:00"}
    slot = next_fire_after(config, datetime(2026, 5, 1, 12, 0), "UTC")
    assert slot == datetime(2026, 5, 2, 9, 0)


def test_a_daily_slot_in_a_zone_with_daylight_saving_keeps_its_local_time() -> None:
    config = {"frequency": "daily", "time": "08:15"}
    zone = ZoneInfo("Europe/London")
    for start in (datetime(2026, 3, 27, 12, 0), datetime(2026, 10, 24, 12, 0)):
        slot = next_fire_after(config, start, "Europe/London")
        local = slot.replace(tzinfo=ZoneInfo("UTC")).astimezone(zone)
        assert (local.hour, local.minute) == (8, 15)


def test_an_unknown_or_missing_zone_falls_back_to_utc() -> None:
    config = {"frequency": "daily", "time": "09:00"}
    assert next_fire_after(config, datetime(2026, 5, 1, 6, 0), "Mars/Olympus") == datetime(2026, 5, 1, 9, 0)
    assert next_fire_after(config, datetime(2026, 5, 1, 6, 0), None) == datetime(2026, 5, 1, 9, 0)
    assert next_fire_after(config, datetime(2026, 5, 1, 6, 0), "") == datetime(2026, 5, 1, 9, 0)


def test_the_module_flags_gate_the_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    assert catalog.module_enabled(None) is True
    with pytest.raises(ValueError):
        catalog.module_enabled("billing")
    monkeypatch.setattr(settings, "MESSAGING_MODULE_ENABLED", False)
    assert catalog.module_enabled(catalog.MESSAGING_MODULE) is False
    monkeypatch.setattr(settings, "AUTOMATIONS_MODULE_ENABLED", False)
    assert catalog.automations_enabled() is False
