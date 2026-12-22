"""SMS service with Twilio"""

import logging
import os

from app.services.provider_errors import ProviderNotConfiguredError, ProviderSendError

try:
    from twilio.rest import Client
except ImportError:
    Client = None

logger = logging.getLogger(__name__)

class SMSService:
    def __init__(self):
        self.account_sid = os.getenv("TWILIO_ACCOUNT_SID")
        self.auth_token = os.getenv("TWILIO_AUTH_TOKEN")
        self.from_number = os.getenv("TWILIO_PHONE_NUMBER")

        if self.account_sid and self.auth_token and Client:
            self.client = Client(self.account_sid, self.auth_token)
        else:
            self.client = None

    def _require_configured(self) -> None:
        if not self.client or not self.from_number:
            raise ProviderNotConfiguredError(
                "Twilio is not configured: set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN "
                "and TWILIO_PHONE_NUMBER"
            )

    def _dispatch(self, to: str, message: str, whatsapp: bool) -> str:
        self._require_configured()
        sender = self.from_number
        recipient = to
        if whatsapp:
            sender = f"whatsapp:{self.from_number}"
            recipient = f"whatsapp:{to}"
        try:
            msg = self.client.messages.create(body=message, from_=sender, to=recipient)
        except Exception as exc:
            logger.exception("Twilio send failed")
            raise ProviderSendError(f"Twilio rejected the message: {exc}") from exc
        if not msg.sid:
            raise ProviderSendError("Twilio did not return a message id")
        return msg.sid

    def send_sms(self, to_number: str, message: str) -> str:
        """Send an SMS and return the Twilio message SID.

        Raises ProviderNotConfiguredError when Twilio credentials are missing and
        ProviderSendError when Twilio rejects the message.
        """
        return self._dispatch(to_number, message, whatsapp=False)

    def send_whatsapp(self, to_number: str, message: str) -> str:
        """Send a WhatsApp message through Twilio and return the message SID."""
        return self._dispatch(to_number, message, whatsapp=True)

    def send_appointment_confirmation(
        self,
        to_number: str,
        appointment_title: str,
        start_time: str
    ) -> str:
        """Send appointment confirmation SMS"""
        message = (
            f"Hi! Your appointment '{appointment_title}' is confirmed for {start_time}. "
            "Reply CONFIRM to confirm or CANCEL to cancel."
        )
        return self.send_sms(to_number, message)

    def send_appointment_reminder(
        self,
        to_number: str,
        appointment_title: str,
        start_time: str
    ) -> str:
        """Send appointment reminder SMS"""
        message = (
            f"Reminder: Your appointment '{appointment_title}' is coming up at {start_time}. "
            "Reply CONFIRM or call if you need to reschedule."
        )
        return self.send_sms(to_number, message)

    def send_payment_confirmation(
        self,
        to_number: str,
        amount: str,
        description: str
    ) -> str:
        """Send payment confirmation SMS"""
        message = f"Payment received: ${amount} for {description}. Thank you!"
        return self.send_sms(to_number, message)

    def send_verification_code(
        self,
        to_number: str,
        code: str
    ) -> str:
        """Send verification code"""
        message = f"Your verification code is: {code}. This code expires in 10 minutes."
        return self.send_sms(to_number, message)

    def send_password_reset(
        self,
        to_number: str,
        reset_url: str
    ) -> str:
        """Send password reset link"""
        message = f"Click this link to reset your password: {reset_url}"
        return self.send_sms(to_number, message)
