from twilio.rest import Client
from app.config import settings
import logging

logger = logging.getLogger(__name__)


class SMSService:
    def __init__(self):
        self.client = Client(
            settings.TWILIO_ACCOUNT_SID,
            settings.TWILIO_AUTH_TOKEN
        )
        self.from_number = settings.TWILIO_PHONE_NUMBER

    async def send_sms(self, to_number: str, message: str) -> bool:
        """Send SMS message"""
        try:
            msg = self.client.messages.create(
                body=message,
                from_=self.from_number,
                to=to_number
            )
            logger.info(f"SMS sent to {to_number}: {msg.sid}")
            return True
        except Exception as e:
            logger.error(f"Error sending SMS: {e}")
            return False

    async def send_appointment_reminder(
        self,
        to_number: str,
        appointment_title: str,
        appointment_time: str
    ) -> bool:
        """Send appointment reminder SMS"""
        message = f"Reminder: {appointment_title} at {appointment_time}. Reply CONFIRM to confirm or CANCEL to cancel."
        return await self.send_sms(to_number, message)

    async def send_verification_code(
        self,
        to_number: str,
        code: str
    ) -> bool:
        """Send verification code"""
        message = f"Your VoiceDesk verification code is: {code}"
        return await self.send_sms(to_number, message)

    async def send_lead_notification(
        self,
        to_number: str,
        lead_name: str,
        lead_phone: str
    ) -> bool:
        """Send lead notification"""
        message = f"New lead: {lead_name} ({lead_phone}). Check your dashboard for details."
        return await self.send_sms(to_number, message)

    async def send_call_summary(
        self,
        to_number: str,
        summary: str
    ) -> bool:
        """Send call summary SMS"""
        truncated = summary[:160] if len(summary) > 160 else summary
        message = f"Call Summary: {truncated}"
        return await self.send_sms(to_number, message)
