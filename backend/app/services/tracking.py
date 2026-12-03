"""Campaign tracking: the UTM-tagged destination link and progress toward a conversion goal.

The link builder only appends parameters, it never rewrites the host or path, and it keeps any
query string the operator already wrote. Goal progress is counted from stored data: a reply is an
inbound message from a recipient after the campaign started, and a booking is an appointment that a
recipient has after the campaign started. Nothing is estimated.
"""

from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    Appointment,
    Campaign,
    CampaignGoalEnum,
    CampaignRecipient,
    CampaignRecipientStatusEnum,
    Conversation,
    Message,
    MessageDirectionEnum,
)

UTM_PARAMETERS = ("utm_source", "utm_medium", "utm_campaign", "utm_content")
ALLOWED_SCHEMES = ("http", "https")


class TrackingError(ValueError):
    """The destination link cannot be tracked."""


@dataclass(frozen=True)
class GoalProgress:
    type: str
    target: int
    achieved: int

    @property
    def met(self) -> bool:
        return self.achieved >= self.target


def validate_target_url(target_url: str | None) -> str | None:
    """A blank destination is no destination. Anything else must be an absolute http or https link."""
    if target_url is None or not target_url.strip():
        return None
    cleaned = target_url.strip()
    parts = urlsplit(cleaned)
    if parts.scheme not in ALLOWED_SCHEMES or not parts.netloc:
        raise TrackingError("The destination must be an absolute http or https link")
    return cleaned


def build_tracked_url(target_url: str | None, utm: dict[str, str | None]) -> str | None:
    """The destination with UTM parameters appended. Existing utm_ parameters are replaced, not duplicated."""
    cleaned = validate_target_url(target_url)
    if cleaned is None:
        return None
    parts = urlsplit(cleaned)
    query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True) if key not in UTM_PARAMETERS]
    for key in UTM_PARAMETERS:
        value = (utm.get(key) or "").strip()
        if value:
            query.append((key, value))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


async def goal_progress(db: AsyncSession, campaign: Campaign) -> GoalProgress | None:
    """How many recipients have met the campaign's goal. Nothing counts before the campaign starts."""
    if not campaign.goal_type or campaign.goal_target is None:
        return None
    achieved = 0
    if campaign.started_at is not None:
        achieved = await _count_goal(db, campaign)
    return GoalProgress(type=campaign.goal_type, target=campaign.goal_target, achieved=achieved)


async def _count_goal(db: AsyncSession, campaign: Campaign) -> int:
    sent_recipients = (
        CampaignRecipient.campaign_id == campaign.id,
        CampaignRecipient.status == CampaignRecipientStatusEnum.SENT,
    )
    if campaign.goal_type == CampaignGoalEnum.REPLY:
        query = (
            select(func.count(distinct(Conversation.contact_id)))
            .select_from(Message)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .join(CampaignRecipient, CampaignRecipient.contact_id == Conversation.contact_id)
            .where(
                *sent_recipients,
                Message.tenant_id == campaign.tenant_id,
                Message.direction == MessageDirectionEnum.INBOUND,
                Conversation.channel == campaign.channel,
                Message.created_at >= campaign.started_at,
            )
        )
    else:
        query = (
            select(func.count(distinct(Appointment.contact_id)))
            .join(CampaignRecipient, CampaignRecipient.contact_id == Appointment.contact_id)
            .where(
                *sent_recipients,
                Appointment.tenant_id == campaign.tenant_id,
                Appointment.created_at >= campaign.started_at,
            )
        )
    return int((await db.execute(query)).scalar() or 0)
