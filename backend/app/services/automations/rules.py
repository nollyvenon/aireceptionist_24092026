"""Rule validation. A saved rule names real triggers, fields, merge fields, modules and staff members.

Every problem found is reported at once, so the builder can show them together. The rule is stored
in normalised form, which is the form the engine reads.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import User
from app.schemas.automations import (
    MAX_ACTIONS,
    MAX_CONDITIONS,
    AutomationActionIn,
    ConditionIn,
    CreateTaskAction,
    NotifyUserAction,
    ScheduleConfigIn,
    SendEmailAction,
    SendSmsAction,
    UpdateFieldAction,
)
from app.services.automations import catalog
from app.services.automations.templates import placeholders

_ACTION_ADAPTER: TypeAdapter = TypeAdapter(AutomationActionIn)
_MODULE_LABELS = {catalog.CRM_MODULE: "CRM", catalog.MESSAGING_MODULE: "messaging"}


class RuleValidationError(Exception):
    """The rule is not valid. Every problem found is in `errors`."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


@dataclass(frozen=True)
class RuleDefinition:
    trigger: str
    trigger_config: dict[str, Any]
    conditions: list[dict[str, Any]]
    actions: list[dict[str, Any]]


def _messages(exc: ValidationError, label: str) -> list[str]:
    return [f"{label}: {error['msg']}" for error in exc.errors()]


def _module_problem(module: str | None) -> str | None:
    if catalog.module_enabled(module):
        return None
    return f"The {_MODULE_LABELS.get(module, module)} module is not enabled for this workspace"


def _condition_problem(condition: ConditionIn, spec: catalog.TriggerSpec) -> str | None:
    entity, _, field = condition.field.partition(".")
    if entity != spec.subject:
        return f"{condition.field} is not a field of this trigger. Use {spec.subject}.<field>"
    kind = spec.condition_fields.get(field)
    if kind is None:
        return f"Unknown field {condition.field}. Use one of: {', '.join(f'{spec.subject}.{name}' for name in spec.condition_fields)}"
    if condition.operator not in catalog.OPERATORS_BY_KIND[kind]:
        return f"'{condition.operator}' does not apply to {kind} fields"
    value = condition.value
    if condition.operator in catalog.VALUELESS_OPERATORS:
        return "This operator takes no value" if value is not None else None
    if value is None:
        return "A value is required for this operator"
    if kind == catalog.NUMBER:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return "A number is required for this field"
        return None
    if not isinstance(value, str) or not value.strip():
        return "A text value is required for this field"
    return None


def _texts(action: AutomationActionIn) -> list[tuple[str, str]]:
    if isinstance(action, SendSmsAction):
        return [("the SMS body", action.body)]
    if isinstance(action, SendEmailAction):
        return [("the email subject", action.subject), ("the email body", action.body)]
    if isinstance(action, CreateTaskAction):
        return [("the task title", action.title)]
    if isinstance(action, NotifyUserAction):
        return [("the notification title", action.title), ("the notification body", action.body)]
    return []


def _action_problems(action: AutomationActionIn, spec: catalog.TriggerSpec) -> list[str]:
    problems: list[str] = []
    module_problem = _module_problem(catalog.ACTIONS[action.type].module)
    if module_problem is not None:
        problems.append(module_problem)
    for label, text in _texts(action):
        for name in placeholders(text):
            if name not in spec.merge_fields:
                problems.append(
                    f"Unknown merge field {{{{{name}}}}} in {label}. Use one of: {', '.join(spec.merge_fields)}"
                )
    if isinstance(action, CreateTaskAction):
        if action.assign_to_owner and action.assignee_user_id is not None:
            problems.append("Choose either a staff member or the owner to assign the task to, not both")
        if action.assign_to_owner and not spec.has_owner:
            problems.append("Assigning to the owner needs a trigger whose subject has an owner")
    elif isinstance(action, UpdateFieldAction):
        if action.target == "lead" and spec.subject != "lead":
            problems.append("Updating a lead needs a trigger about a lead")
        allowed_fields = catalog.UPDATABLE_FIELDS[action.target]
        if action.field not in allowed_fields:
            problems.append(f"The {action.field} field cannot be updated on a {action.target}")
        elif action.value not in allowed_fields[action.field]:
            problems.append(f"{action.value} is not a value for {action.field}. Use one of: {', '.join(allowed_fields[action.field])}")
    elif isinstance(action, NotifyUserAction):
        if (action.user_id is not None) == action.notify_owner:
            problems.append("Choose one recipient: a staff member, or the owner of the subject")
        if action.notify_owner and not spec.has_owner:
            problems.append("Notifying the owner needs a trigger whose subject has an owner")
    return problems


def validate_definition(
    *,
    trigger: str,
    trigger_config: dict[str, Any],
    conditions: list[dict[str, Any]],
    actions: list[dict[str, Any]],
) -> RuleDefinition:
    """Check a rule against the catalog and return it in normalised form. Raises RuleValidationError."""
    spec = catalog.TRIGGERS.get(trigger)
    if spec is None:
        raise RuleValidationError([f"Unknown trigger: {trigger}. Use one of: {', '.join(catalog.TRIGGERS)}"])
    errors: list[str] = []
    module_problem = _module_problem(spec.module)
    if module_problem is not None:
        errors.append(module_problem)

    normalized_config: dict[str, Any] = {}
    if spec.schedule:
        try:
            normalized_config = ScheduleConfigIn.model_validate(trigger_config).model_dump(mode="json")
        except ValidationError as exc:
            errors.extend(_messages(exc, "Schedule"))
    elif trigger_config:
        errors.append("This trigger takes no settings")

    if len(conditions) > MAX_CONDITIONS:
        errors.append(f"A rule takes at most {MAX_CONDITIONS} conditions")
    normalized_conditions: list[dict[str, Any]] = []
    for index, raw in enumerate(conditions, start=1):
        try:
            condition = ConditionIn.model_validate(raw)
        except ValidationError as exc:
            errors.extend(_messages(exc, f"Condition {index}"))
            continue
        problem = _condition_problem(condition, spec)
        if problem is not None:
            errors.append(f"Condition {index}: {problem}")
        normalized_conditions.append(condition.model_dump(mode="json"))

    if not actions:
        errors.append("A rule needs at least one action")
    if len(actions) > MAX_ACTIONS:
        errors.append(f"A rule takes at most {MAX_ACTIONS} actions")
    normalized_actions: list[dict[str, Any]] = []
    for index, raw in enumerate(actions, start=1):
        try:
            action = _ACTION_ADAPTER.validate_python(raw)
        except ValidationError as exc:
            errors.extend(_messages(exc, f"Action {index}"))
            continue
        errors.extend(f"Action {index}: {problem}" for problem in _action_problems(action, spec))
        normalized_actions.append(action.model_dump(mode="json", exclude_none=True))

    if errors:
        raise RuleValidationError(errors)
    return RuleDefinition(
        trigger=trigger,
        trigger_config=normalized_config,
        conditions=normalized_conditions,
        actions=normalized_actions,
    )


async def check_references(db: AsyncSession, tenant_id: UUID, definition: RuleDefinition) -> None:
    """Every staff member a rule names must be an active member of the same workspace."""
    named: set[str] = set()
    for action in definition.actions:
        if action["type"] == "create_task" and action.get("assignee_user_id"):
            named.add(action["assignee_user_id"])
        if action["type"] == "notify_user" and action.get("user_id"):
            named.add(action["user_id"])
    if not named:
        return
    ids = {UUID(value) for value in named}
    result = await db.execute(
        select(User.id).where(User.tenant_id == tenant_id, User.id.in_(ids), User.is_active.is_(True))
    )
    found = {str(user_id) for user_id in result.scalars().all()}
    missing = sorted(named - found)
    if missing:
        raise RuleValidationError(
            [f"Staff member {user_id} is not an active member of this workspace" for user_id in missing]
        )


async def validate_for_tenant(
    db: AsyncSession,
    tenant_id: UUID,
    *,
    trigger: str,
    trigger_config: dict[str, Any],
    conditions: list[dict[str, Any]],
    actions: list[dict[str, Any]],
) -> RuleDefinition:
    """validate_definition plus the checks that need the database. Use this for every save."""
    definition = validate_definition(
        trigger=trigger,
        trigger_config=trigger_config,
        conditions=conditions,
        actions=actions,
    )
    await check_references(db, tenant_id, definition)
    return definition
