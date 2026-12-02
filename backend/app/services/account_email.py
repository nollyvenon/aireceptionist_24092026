"""Account emails: password reset, email verification and invitations.

Each email carries a single-use link to the web app. SMTP delivery is built on EmailService and
is verified only against a fake sender in tests; live SMTP is unverified until credentials exist.
"""

import html
import logging

from app.config import settings
from app.services.email_service import EmailService

logger = logging.getLogger(__name__)


def _link(path: str, raw_token: str) -> str:
    return f"{settings.FRONTEND_URL.rstrip('/')}{path}?token={raw_token}"


async def _send(recipient: str, subject: str, intro: str, link: str) -> bool:
    safe_link = html.escape(link, quote=True)
    body = (
        f"<p>{html.escape(intro)}</p>"
        f'<p><a href="{safe_link}">{safe_link}</a></p>'
        "<p>If you did not expect this email, you can ignore it.</p>"
    )
    text = f"{intro}\n\n{link}\n\nIf you did not expect this email, you can ignore it."
    sent = await EmailService().send_email(recipient, subject, body, text)
    if not sent:
        logger.error("Account email to %s could not be delivered", recipient)
    return sent


async def send_password_reset(recipient: str, raw_token: str) -> bool:
    return await _send(
        recipient,
        "Reset your VoiceDesk AI password",
        "Use this link to choose a new password. It expires in 30 minutes.",
        _link("/auth/reset-password", raw_token),
    )


async def send_email_verification(recipient: str, raw_token: str) -> bool:
    return await _send(
        recipient,
        "Verify your VoiceDesk AI email",
        "Confirm this email address for your VoiceDesk AI account. The link expires in 24 hours.",
        _link("/auth/verify-email", raw_token),
    )


async def send_invitation(recipient: str, workspace: str, raw_token: str) -> bool:
    return await _send(
        recipient,
        f"You are invited to {workspace} on VoiceDesk AI",
        f"You have been invited to join {workspace}. The invitation expires in 7 days.",
        _link("/auth/accept-invitation", raw_token),
    )
