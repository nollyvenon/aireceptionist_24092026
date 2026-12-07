"""AI copilot actions for staff: next-best-action on leads and deals, call summaries and reply drafts.

Every action follows one path (see docs/phases/phase-6-ai-copilot.md):

1. The subject is loaded inside the caller's workspace. A missing record stops here and nothing is recorded.
2. A call slot is reserved against the workspace's daily limit. The reservation is a `pending` row, written
   under a per-workspace advisory lock, so concurrent requests cannot overrun the limit together.
3. The prompt is built from allowlisted fields and redacted, so the provider never receives the raw
   personal values of the record.
4. The workspace's own OpenAI connection (AIService) produces the reply. Without a connection nothing is sent.
5. The reply is parsed strictly, its redaction tokens are restored for staff, and the attempt is settled as
   `succeeded`, `failed` or `refused`. Every settled attempt writes an audit row. No prompt or reply text is stored.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Callable, Literal
from uuid import UUID, uuid4

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.models import AuditLog, CopilotCall, CopilotCallStatusEnum, CopilotTenantLimit
from app.services import copilot_context
from app.services.copilot_context import Subject
from app.services.clock import utc_now
from app.services.copilot_errors import CopilotLimitReached, CopilotProviderError, CopilotUnavailable
from app.services.copilot_prompts import (
    DRAFT_MAX_TOKENS,
    DRAFT_TEMPERATURE,
    NEXT_ACTIONS_MAX_TOKENS,
    NEXT_ACTIONS_SYSTEM,
    NEXT_ACTIONS_TEMPERATURE,
    REPLY_SYSTEM,
    SUMMARY_MAX_TOKENS,
    SUMMARY_SYSTEM,
    SUMMARY_TEMPERATURE,
    CopilotOutputError,
    parse_next_actions,
    parse_reply_draft,
    parse_summary,
)
from app.services.pii_redaction import PiiRedactor
from app.services.workspace_clients import optional_ai_service

logger = logging.getLogger(__name__)

WINDOW = timedelta(hours=24)
STALE_PENDING = timedelta(minutes=10)
MAX_LIMIT_OVERRIDE = 10000
FEATURE_NEXT_ACTIONS = "next_actions"
FEATURE_CALL_SUMMARY = "call_summary"
FEATURE_REPLY_DRAFT = "reply_draft"
SUBJECT_LEAD = "lead"
SUBJECT_DEAL = "deal"
SUBJECT_CALL = "call"
SUBJECT_CONVERSATION = "conversation"
NOT_CONNECTED_MESSAGE = "OpenAI is not connected. Add its API key under Settings > Providers."


@dataclass(frozen=True)
class Actor:
    """Who asked, and the request details recorded on every audit row."""

    user_id: UUID
    ip_address: str | None
    user_agent: str | None


@dataclass(frozen=True)
class Usage:
    daily_limit: int
    default_limit: int
    override: bool
    used_last_24h: int

    @property
    def remaining(self) -> int:
        return max(0, self.daily_limit - self.used_last_24h)


@dataclass(frozen=True)
class _Spec:
    """What one feature asks of the model and how its reply is read."""

    feature: str
    system: str
    temperature: float
    max_tokens: int
    parse: Callable[[str | None], Any]


@dataclass(frozen=True)
class _Target:
    """Which record an attempt is about, for the audit trail."""

    subject_type: str
    subject_id: UUID
    channel: str | None = None


async def _effective_limit(db: AsyncSession, tenant_id: UUID) -> tuple[int, bool]:
    row = (
        await db.execute(select(CopilotTenantLimit).where(CopilotTenantLimit.tenant_id == tenant_id))
    ).scalar_one_or_none()
    if row is not None:
        return row.daily_limit, True
    return settings.COPILOT_DAILY_LIMIT_PER_TENANT, False


async def _used_in_window(db: AsyncSession, tenant_id: UUID, now) -> int:
    count = await db.execute(
        select(func.count(CopilotCall.id)).where(
            CopilotCall.tenant_id == tenant_id,
            CopilotCall.status.in_(CopilotCallStatusEnum.COUNTED),
            CopilotCall.created_at >= now - WINDOW,
        )
    )
    return int(count.scalar_one())


def _audit(db: AsyncSession, tenant_id: UUID, actor: Actor, action: str, resource_id: str, changes: dict) -> None:
    db.add(
        AuditLog(
            tenant_id=tenant_id,
            user_id=actor.user_id,
            action=action,
            resource_type="copilot",
            resource_id=resource_id,
            changes=changes,
            ip_address=actor.ip_address,
            user_agent=actor.user_agent,
            created_at=utc_now(),
        )
    )


async def _reserve(db: AsyncSession, tenant_id: UUID, actor: Actor, spec: _Spec, target: _Target) -> UUID:
    """Reserve one call against the daily limit, or record a refusal and raise.

    The advisory lock is transaction-scoped, so it is released by the commit below, before the provider is called.
    """
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"copilot:{tenant_id}"})
    now = utc_now()
    await db.execute(
        update(CopilotCall)
        .where(
            CopilotCall.tenant_id == tenant_id,
            CopilotCall.status == CopilotCallStatusEnum.PENDING,
            CopilotCall.created_at < now - STALE_PENDING,
        )
        .values(status=CopilotCallStatusEnum.FAILED, error_code="interrupted", completed_at=now)
    )
    daily_limit, _ = await _effective_limit(db, tenant_id)
    used = await _used_in_window(db, tenant_id, now)
    attempt_id = uuid4()
    refused = used >= daily_limit
    status = CopilotCallStatusEnum.REFUSED if refused else CopilotCallStatusEnum.PENDING
    db.add(
        CopilotCall(
            id=attempt_id,
            tenant_id=tenant_id,
            user_id=actor.user_id,
            feature=spec.feature,
            subject_type=target.subject_type,
            subject_id=target.subject_id,
            channel=target.channel,
            status=status,
            error_code="limit_reached" if refused else None,
            created_at=now,
            completed_at=now if refused else None,
        )
    )
    if refused:
        _audit(
            db,
            tenant_id,
            actor,
            f"copilot.{spec.feature}",
            str(target.subject_id),
            {"status": CopilotCallStatusEnum.REFUSED, "error_code": "limit_reached", "daily_limit": daily_limit},
        )
    await db.commit()
    if refused:
        raise CopilotLimitReached(daily_limit)
    return attempt_id


async def _settle(
    db: AsyncSession,
    tenant_id: UUID,
    actor: Actor,
    spec: _Spec,
    target: _Target,
    attempt_id: UUID,
    *,
    status: str,
    error_code: str | None = None,
    model: str | None = None,
    redactor: PiiRedactor | None = None,
    prompt_characters: int = 0,
    output_characters: int = 0,
) -> None:
    redactions = dict(redactor.counts) if redactor is not None else {}
    completed = utc_now()
    await db.execute(
        update(CopilotCall)
        .where(CopilotCall.id == attempt_id)
        .values(
            status=status,
            error_code=error_code,
            model=model,
            redactions=redactions,
            prompt_characters=prompt_characters,
            output_characters=output_characters,
            completed_at=completed,
        )
    )
    _audit(
        db,
        tenant_id,
        actor,
        f"copilot.{spec.feature}",
        str(target.subject_id),
        {
            "status": status,
            "error_code": error_code,
            "subject_type": target.subject_type,
            "channel": target.channel,
            "redactions": redactions,
            "prompt_characters": prompt_characters,
            "output_characters": output_characters,
        },
    )
    await db.commit()


async def _execute(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    actor: Actor,
    spec: _Spec,
    target: _Target,
    subject: Subject,
    instruction: str | None = None,
) -> Any:
    attempt_id = await _reserve(db, tenant_id, actor, spec, target)
    redactor = PiiRedactor(subject.known)
    user_message = subject.text if not instruction else f"{subject.text}\nStaff instruction: {instruction}"
    prompt = redactor.redact(user_message)
    settle = dict(redactor=redactor, prompt_characters=len(prompt))

    try:
        ai = await optional_ai_service(db, tenant_id)
    except Exception as exc:  # noqa: BLE001 - a saved credential that cannot be read is reported as a failed attempt
        logger.error("Copilot could not load the workspace AI connection: %s", type(exc).__name__)
        await _settle(db, tenant_id, actor, spec, target, attempt_id, status=CopilotCallStatusEnum.FAILED, error_code="provider_unavailable", **settle)
        raise CopilotProviderError("The AI provider is not available right now. Try again later.") from exc
    if ai is None:
        await _settle(db, tenant_id, actor, spec, target, attempt_id, status=CopilotCallStatusEnum.REFUSED, error_code="provider_not_connected", **settle)
        raise CopilotUnavailable(NOT_CONNECTED_MESSAGE)

    try:
        raw = await asyncio.to_thread(
            ai.generate_response,
            [{"role": "user", "content": prompt}],
            spec.system,
            spec.temperature,
            spec.max_tokens,
        )
    except Exception as exc:  # noqa: BLE001 - provider failures are reported as one generic error
        logger.error("Copilot %s failed for tenant %s: %s", spec.feature, tenant_id, type(exc).__name__)
        await _settle(db, tenant_id, actor, spec, target, attempt_id, status=CopilotCallStatusEnum.FAILED, error_code="provider_error", model=ai.model, **settle)
        raise CopilotProviderError("The AI provider did not return a result. Try again later.") from exc

    try:
        parsed = spec.parse(raw)
    except CopilotOutputError as exc:
        await _settle(db, tenant_id, actor, spec, target, attempt_id, status=CopilotCallStatusEnum.FAILED, error_code="invalid_output", model=ai.model, output_characters=len(raw or ""), **settle)
        raise CopilotProviderError(f"{exc} Try again.") from exc

    restored = redactor.restore_payload(parsed)
    await _settle(db, tenant_id, actor, spec, target, attempt_id, status=CopilotCallStatusEnum.SUCCEEDED, model=ai.model, output_characters=len(raw or ""), **settle)
    return restored


async def suggest_next_actions(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    actor: Actor,
    subject_type: Literal["lead", "deal"],
    subject_id: UUID,
) -> list[dict[str, str]]:
    """Up to three next steps for a lead or a deal. Suggestions only: nothing is changed or sent."""
    if subject_type == SUBJECT_LEAD:
        subject = await copilot_context.lead_subject(db, tenant_id, subject_id)
    else:
        subject = await copilot_context.deal_subject(db, tenant_id, subject_id)
    spec = _Spec(FEATURE_NEXT_ACTIONS, NEXT_ACTIONS_SYSTEM, NEXT_ACTIONS_TEMPERATURE, NEXT_ACTIONS_MAX_TOKENS, parse_next_actions)
    return await _execute(db, tenant_id=tenant_id, actor=actor, spec=spec, target=_Target(subject_type, subject_id), subject=subject)


async def summarize_call(db: AsyncSession, *, tenant_id: UUID, actor: Actor, call_id: UUID) -> str:
    """A two or three sentence summary of a call's transcript, for review. The stored summary is not changed."""
    subject = await copilot_context.call_subject(db, tenant_id, call_id)
    spec = _Spec(FEATURE_CALL_SUMMARY, SUMMARY_SYSTEM, SUMMARY_TEMPERATURE, SUMMARY_MAX_TOKENS, parse_summary)
    return await _execute(db, tenant_id=tenant_id, actor=actor, spec=spec, target=_Target(SUBJECT_CALL, call_id), subject=subject)


async def draft_reply(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    actor: Actor,
    conversation_id: UUID,
    instruction: str | None,
) -> dict[str, str]:
    """A reply for the conversation's channel. It is text for review: nothing is sent."""
    channel, subject = await copilot_context.conversation_subject(db, tenant_id, conversation_id)
    spec = _Spec(FEATURE_REPLY_DRAFT, REPLY_SYSTEM, DRAFT_TEMPERATURE, DRAFT_MAX_TOKENS, lambda raw: parse_reply_draft(raw, channel))
    target = _Target(SUBJECT_CONVERSATION, conversation_id, channel)
    draft = await _execute(db, tenant_id=tenant_id, actor=actor, spec=spec, target=target, subject=subject, instruction=instruction)
    return {"channel": channel, **draft}


async def usage(db: AsyncSession, *, tenant_id: UUID) -> Usage:
    daily_limit, override = await _effective_limit(db, tenant_id)
    used = await _used_in_window(db, tenant_id, utc_now())
    return Usage(daily_limit=daily_limit, default_limit=settings.COPILOT_DAILY_LIMIT_PER_TENANT, override=override, used_last_24h=used)


async def set_daily_limit(db: AsyncSession, *, tenant_id: UUID, actor: Actor, daily_limit: int) -> Usage:
    """Set this workspace's own daily limit. Zero switches copilot calls off for the workspace."""
    if not 0 <= daily_limit <= MAX_LIMIT_OVERRIDE:
        raise ValueError("daily_limit is out of range")
    row = (
        await db.execute(select(CopilotTenantLimit).where(CopilotTenantLimit.tenant_id == tenant_id))
    ).scalar_one_or_none()
    previous, _ = await _effective_limit(db, tenant_id)
    if row is None:
        db.add(CopilotTenantLimit(tenant_id=tenant_id, daily_limit=daily_limit, updated_by=actor.user_id))
    else:
        row.daily_limit = daily_limit
        row.updated_by = actor.user_id
    _audit(db, tenant_id, actor, "copilot.limit_changed", str(tenant_id), {"from": previous, "to": daily_limit})
    await db.commit()
    return await usage(db, tenant_id=tenant_id)


async def history(db: AsyncSession, *, tenant_id: UUID, page: int, page_size: int) -> tuple[int, list[CopilotCall]]:
    """Copilot attempts for the workspace, newest first. Metadata only: no prompt or reply text is stored."""
    total = (
        await db.execute(select(func.count(CopilotCall.id)).where(CopilotCall.tenant_id == tenant_id))
    ).scalar_one()
    rows = (
        await db.execute(
            select(CopilotCall)
            .where(CopilotCall.tenant_id == tenant_id)
            .order_by(CopilotCall.created_at.desc(), CopilotCall.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    return int(total), list(rows)


__all__ = [
    "Actor",
    "Usage",
    "draft_reply",
    "history",
    "set_daily_limit",
    "summarize_call",
    "suggest_next_actions",
    "usage",
]
