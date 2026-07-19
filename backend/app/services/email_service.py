import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from app.config import settings
import logging
import asyncio

logger = logging.getLogger(__name__)


class EmailService:
    def __init__(self):
        self.smtp_server = settings.SMTP_SERVER
        self.smtp_port = settings.SMTP_PORT
        self.sender_email = settings.SMTP_USER
        self.sender_password = settings.SMTP_PASSWORD

    async def send_email(
        self,
        recipient: str,
        subject: str,
        html_content: str,
        text_content: str = None
    ) -> bool:
        """Send email asynchronously"""
        try:
            await asyncio.to_thread(
                self._send_email_sync,
                recipient,
                subject,
                html_content,
                text_content
            )
            logger.info(f"Email sent to {recipient}")
            return True
        except Exception as e:
            logger.error(f"Error sending email: {e}")
            return False

    def _send_email_sync(
        self,
        recipient: str,
        subject: str,
        html_content: str,
        text_content: str = None
    ):
        """Send email synchronously"""
        message = MIMEMultipart("alternative")
        message["Subject"] = subject
        message["From"] = self.sender_email
        message["To"] = recipient

        if text_content:
            message.attach(MIMEText(text_content, "plain"))
        message.attach(MIMEText(html_content, "html"))

        with smtplib.SMTP(self.smtp_server, self.smtp_port) as server:
            server.starttls()
            server.login(self.sender_email, self.sender_password)
            server.sendmail(self.sender_email, recipient, message.as_string())

    async def send_appointment_reminder(
        self,
        recipient: str,
        appointment_title: str,
        appointment_time: str
    ) -> bool:
        """Send appointment reminder"""
        html_content = f"""
        <h2>Appointment Reminder</h2>
        <p>This is a reminder for your upcoming appointment:</p>
        <p><strong>{appointment_title}</strong></p>
        <p>Time: {appointment_time}</p>
        <p>Thank you!</p>
        """

        return await self.send_email(
            recipient,
            f"Appointment Reminder: {appointment_title}",
            html_content
        )

    async def send_welcome_email(self, recipient: str, company_name: str) -> bool:
        """Send welcome email"""
        html_content = f"""
        <h2>Welcome to VoiceDesk AI!</h2>
        <p>Thank you for signing up, {company_name}.</p>
        <p>Your AI receptionist is ready to start answering calls 24/7.</p>
        <p><a href="https://app.voicedesk.ai/onboarding">Get Started</a></p>
        """

        return await self.send_email(
            recipient,
            "Welcome to VoiceDesk AI",
            html_content
        )

    async def send_call_transcript(
        self,
        recipient: str,
        transcript: str,
        summary: str
    ) -> bool:
        """Send call transcript via email"""
        html_content = f"""
        <h2>Call Transcript</h2>
        <h3>Summary</h3>
        <p>{summary}</p>
        <h3>Full Transcript</h3>
        <pre>{transcript}</pre>
        """

        return await self.send_email(
            recipient,
            "Call Transcript",
            html_content
        )
