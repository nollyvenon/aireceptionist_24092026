"""Email service"""

import logging
import os
from typing import Optional

from app.services.provider_errors import ProviderNotConfiguredError, ProviderSendError

try:
    from sendgrid import SendGridAPIClient
    from sendgrid.helpers.mail import Mail
except ImportError:
    SendGridAPIClient = None

logger = logging.getLogger(__name__)

class EmailService:
    def __init__(self):
        self.sendgrid_api_key = os.getenv("SENDGRID_API_KEY")
        self.from_email = os.getenv("SENDGRID_FROM_EMAIL", "noreply@glacierai.com")

        if self.sendgrid_api_key and SendGridAPIClient:
            self.sg = SendGridAPIClient(self.sendgrid_api_key)
        else:
            self.sg = None

    def send_email(
        self,
        to_email: str,
        subject: str,
        html_content: str,
        plain_text: Optional[str] = None
    ) -> str:
        """Send an email through SendGrid and return the SendGrid message id.

        Raises ProviderNotConfiguredError when SENDGRID_API_KEY is missing and
        ProviderSendError when SendGrid does not accept the message.
        """
        if not self.sg:
            raise ProviderNotConfiguredError(
                "SendGrid is not configured: set SENDGRID_API_KEY and SENDGRID_FROM_EMAIL"
            )

        message = Mail(
            from_email=self.from_email,
            to_emails=to_email,
            subject=subject,
            plain_text_content=plain_text or "",
            html_content=html_content,
        )
        try:
            response = self.sg.send(message)
        except Exception as exc:
            logger.exception("SendGrid send failed")
            raise ProviderSendError(f"SendGrid rejected the message: {exc}") from exc
        if response.status_code not in (200, 202):
            raise ProviderSendError(f"SendGrid returned HTTP {response.status_code}")
        message_id = response.headers.get("X-Message-Id") if response.headers else None
        return message_id or ""

    def send_appointment_confirmation(
        self,
        to_email: str,
        customer_name: str,
        appointment_title: str,
        start_time: str,
        location: str
    ) -> str:
        """Send appointment confirmation email"""
        html_content = f"""
        <html>
            <body style="font-family: Arial, sans-serif;">
                <h2>Appointment Confirmation</h2>
                <p>Hi {customer_name},</p>
                <p>Your appointment has been confirmed:</p>
                <ul>
                    <li><strong>Title:</strong> {appointment_title}</li>
                    <li><strong>Date & Time:</strong> {start_time}</li>
                    <li><strong>Location:</strong> {location}</li>
                </ul>
                <p>Please arrive 10 minutes early.</p>
                <p>Best regards,<br>GLACIER AI Team</p>
            </body>
        </html>
        """

        return self.send_email(
            to_email,
            "Appointment Confirmation",
            html_content
        )

    def send_appointment_reminder(
        self,
        to_email: str,
        customer_name: str,
        appointment_title: str,
        start_time: str
    ) -> str:
        """Send appointment reminder email"""
        html_content = f"""
        <html>
            <body style="font-family: Arial, sans-serif;">
                <h2>Appointment Reminder</h2>
                <p>Hi {customer_name},</p>
                <p>This is a reminder about your upcoming appointment:</p>
                <ul>
                    <li><strong>Title:</strong> {appointment_title}</li>
                    <li><strong>Date & Time:</strong> {start_time}</li>
                </ul>
                <p>Please confirm your attendance or reschedule if needed.</p>
                <p>Best regards,<br>GLACIER AI Team</p>
            </body>
        </html>
        """

        return self.send_email(
            to_email,
            "Appointment Reminder",
            html_content
        )

    def send_payment_receipt(
        self,
        to_email: str,
        customer_name: str,
        amount: str,
        description: str
    ) -> str:
        """Send payment receipt email"""
        html_content = f"""
        <html>
            <body style="font-family: Arial, sans-serif;">
                <h2>Payment Receipt</h2>
                <p>Hi {customer_name},</p>
                <p>Thank you for your payment:</p>
                <ul>
                    <li><strong>Description:</strong> {description}</li>
                    <li><strong>Amount:</strong> {amount}</li>
                </ul>
                <p>Best regards,<br>GLACIER AI Team</p>
            </body>
        </html>
        """

        return self.send_email(
            to_email,
            "Payment Receipt",
            html_content
        )
