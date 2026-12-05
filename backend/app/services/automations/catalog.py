"""What a rule may be: the triggers it can fire on, the fields its conditions and messages may read, and its actions.

The rules builder reads this catalog and the rules validator checks saved rules against it, so the
builder and the engine cannot disagree about what exists. A trigger is listed here only once the code
that emits its event is wired. The support phase adds ticket.created when tickets exist.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.config import settings
from app.models.models import LeadStatusEnum

LEAD_CREATED = "lead.created"
CALL_MISSED = "call.missed"
CALL_COMPLETED = "call.completed"
DEAL_STAGE_CHANGED = "deal.stage_changed"
SCHEDULE_RECURRING = "schedule.recurring"

SEND_SMS = "send_sms"
SEND_EMAIL = "send_email"
CREATE_TASK = "create_task"
UPDATE_FIELD = "update_field"
NOTIFY_USER = "notify_user"

CRM_MODULE = "crm"
MESSAGING_MODULE = "messaging"

TEXT = "text"
NUMBER = "number"
LIST = "list"

OPERATORS_BY_KIND: dict[str, tuple[str, ...]] = {
    TEXT: ("eq", "neq", "contains", "is_set", "is_not_set"),
    NUMBER: ("eq", "neq", "gt", "gte", "lt", "lte", "is_set", "is_not_set"),
    LIST: ("contains", "is_set", "is_not_set"),
}
VALUELESS_OPERATORS = ("is_set", "is_not_set")
OPERATORS: tuple[str, ...] = tuple(
    sorted({operator for operators in OPERATORS_BY_KIND.values() for operator in operators})
)

SCHEDULE_FREQUENCIES = ("hourly", "daily")
LEAD_STATUS_VALUES: tuple[str, ...] = tuple(
    status for status in LeadStatusEnum.ALL if status != LeadStatusEnum.CONVERTED
)
PRIORITY_VALUES = ("high", "medium", "low")

# Fields that messages and task titles may show. A contact is only present when the event has one.
CONTACT_MERGE_FIELDS = ("contact.first_name", "contact.last_name", "contact.email", "contact.phone")
CONTACT_CONDITION_FIELDS: dict[str, str] = {
    "lead_status": TEXT,
    "priority": TEXT,
    "source": TEXT,
    "lead_score": NUMBER,
    "tags": LIST,
}


@dataclass(frozen=True)
class TriggerSpec:
    key: str
    label: str
    # The entity the trigger is about. Conditions read its fields as "<subject>.<field>".
    subject: str
    # The module that must be enabled for the trigger to fire. None means always available.
    module: str | None
    condition_fields: dict[str, str]
    subject_merge_fields: tuple[str, ...]
    # Whether the subject has an owner (a staff user) that notify and assign steps can reach.
    has_owner: bool = False
    schedule: bool = False

    @property
    def merge_fields(self) -> tuple[str, ...]:
        return self.subject_merge_fields + CONTACT_MERGE_FIELDS


TRIGGERS: dict[str, TriggerSpec] = {
    LEAD_CREATED: TriggerSpec(
        key=LEAD_CREATED,
        label="A new lead is created",
        subject="lead",
        module=CRM_MODULE,
        condition_fields={"status": TEXT, "source": TEXT, "score": NUMBER},
        subject_merge_fields=("lead.first_name", "lead.last_name", "lead.email", "lead.phone", "lead.company_name", "lead.source"),
        has_owner=True,
    ),
    CALL_MISSED: TriggerSpec(
        key=CALL_MISSED,
        label="A call is missed",
        subject="call",
        module=None,
        condition_fields={"status": TEXT, "direction": TEXT, "duration_seconds": NUMBER},
        subject_merge_fields=("call.from_number", "call.to_number"),
    ),
    CALL_COMPLETED: TriggerSpec(
        key=CALL_COMPLETED,
        label="A call is completed",
        subject="call",
        module=None,
        condition_fields={"status": TEXT, "direction": TEXT, "duration_seconds": NUMBER},
        subject_merge_fields=("call.from_number", "call.to_number"),
    ),
    DEAL_STAGE_CHANGED: TriggerSpec(
        key=DEAL_STAGE_CHANGED,
        label="A deal moves to another stage",
        subject="deal",
        module=CRM_MODULE,
        condition_fields={"stage_key": TEXT, "from_stage": TEXT, "status": TEXT, "amount": NUMBER},
        subject_merge_fields=("deal.title", "deal.stage_key", "deal.from_stage", "deal.amount", "deal.currency"),
        has_owner=True,
    ),
    SCHEDULE_RECURRING: TriggerSpec(
        key=SCHEDULE_RECURRING,
        label="On a schedule, for each contact in a segment",
        subject="contact",
        module=None,
        condition_fields=dict(CONTACT_CONDITION_FIELDS),
        subject_merge_fields=(),
        schedule=True,
    ),
}


@dataclass(frozen=True)
class ActionSpec:
    key: str
    label: str
    module: str | None


ACTIONS: dict[str, ActionSpec] = {
    SEND_SMS: ActionSpec(SEND_SMS, "Send an SMS to the contact", MESSAGING_MODULE),
    SEND_EMAIL: ActionSpec(SEND_EMAIL, "Send an email to the contact", MESSAGING_MODULE),
    CREATE_TASK: ActionSpec(CREATE_TASK, "Create a task", None),
    UPDATE_FIELD: ActionSpec(UPDATE_FIELD, "Update a field", None),
    NOTIFY_USER: ActionSpec(NOTIFY_USER, "Notify a staff member", None),
}

# Fields an update step may write, by the entity it writes to, with the values each accepts.
UPDATABLE_FIELDS: dict[str, dict[str, tuple[str, ...]]] = {
    "contact": {"lead_status": LEAD_STATUS_VALUES, "priority": PRIORITY_VALUES},
    "lead": {"status": LEAD_STATUS_VALUES},
}


def module_enabled(module: str | None) -> bool:
    if module is None:
        return True
    if module == CRM_MODULE:
        return settings.CRM_MODULE_ENABLED
    if module == MESSAGING_MODULE:
        return settings.MESSAGING_MODULE_ENABLED
    raise ValueError(f"Unknown module: {module}")


def automations_enabled() -> bool:
    return settings.AUTOMATIONS_MODULE_ENABLED
