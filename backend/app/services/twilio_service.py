from typing import Mapping, Optional
from urllib.parse import urljoin, urlsplit

import httpx
from twilio.request_validator import RequestValidator
from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse
from app.services.provider_errors import ProviderNotConfiguredError
import logging

logger = logging.getLogger(__name__)

# Recordings are downloaded into memory for streaming, so their size is capped.
MAX_RECORDING_BYTES = 50 * 1024 * 1024
RECORDING_DOWNLOAD_TIMEOUT_SECONDS = 30.0


def validate_webhook_signature(
    auth_token: str, url: str, params: Mapping[str, str], signature: str
) -> bool:
    """True when the X-Twilio-Signature header matches the request. Uses the workspace's own token."""
    if not auth_token or not signature:
        return False
    return RequestValidator(auth_token).validate(url, dict(params), signature)


TWILIO_API_HOST = "api.twilio.com"
MAX_RECORDING_REDIRECTS = 3


def _is_twilio_api(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.hostname == TWILIO_API_HOST


async def download_recording_audio(
    recording_url: str,
    account_sid: str,
    auth_token: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bytes:
    """Fetch a recording's audio with the workspace's Twilio credentials. Raises on failure or oversize.

    The auth token is only ever sent to the Twilio API host. A redirect is followed only when it stays
    on that host, so the credentials are never handed to another server.
    """
    if not _is_twilio_api(recording_url):
        raise ValueError("Recording address is not a Twilio API address")
    url = recording_url
    async with httpx.AsyncClient(
        transport=transport,
        auth=(account_sid, auth_token),
        follow_redirects=False,
        timeout=RECORDING_DOWNLOAD_TIMEOUT_SECONDS,
    ) as http:
        for _ in range(MAX_RECORDING_REDIRECTS + 1):
            async with http.stream("GET", url) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers.get("location", ""))
                    if not _is_twilio_api(url):
                        raise ValueError("Recording redirected outside the Twilio API")
                    continue
                response.raise_for_status()
                chunks: list[bytes] = []
                total = 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > MAX_RECORDING_BYTES:
                        raise ValueError("Recording exceeds the maximum size")
                    chunks.append(chunk)
                return b"".join(chunks)
    raise ValueError("Recording redirected too many times")


class TwilioService:
    def __init__(self, account_sid: str = "", auth_token: str = "", client: Client | None = None):
        """Run on the workspace's own Twilio account. Calls refuse to run without credentials."""
        self.account_sid = account_sid
        self.client = client
        if self.client is None and account_sid and auth_token:
            self.client = Client(account_sid, auth_token)

    def _require_client(self) -> Client:
        if self.client is None:
            raise ProviderNotConfiguredError(
                "Twilio is not connected. Add its credentials under Settings > Providers."
            )
        return self.client

    def create_call(
        self,
        from_number: str,
        to_number: str,
        twiml_url: str,
        status_callback: Optional[str] = None,
    ) -> str:
        """Create an outbound call. Provider status changes are posted to status_callback when given."""
        client = self._require_client()
        options = {"to": to_number, "from_": from_number, "url": twiml_url}
        if status_callback:
            options["status_callback"] = status_callback
            options["status_callback_method"] = "POST"
        try:
            call = client.calls.create(**options)
            logger.info(f"Created call {call.sid}")
            return call.sid
        except Exception as e:
            logger.error(f"Error creating call: {e}")
            raise

    def send_message(
        self,
        from_address: str,
        to_address: str,
        body: str,
        status_callback: Optional[str] = None,
    ) -> str:
        """Send an SMS or WhatsApp message and return Twilio's message SID. Delivery is reported to status_callback."""
        client = self._require_client()
        options = {"to": to_address, "from_": from_address, "body": body}
        if status_callback:
            options["status_callback"] = status_callback
        try:
            message = client.messages.create(**options)
            logger.info("Created message %s", message.sid)
            return message.sid
        except Exception as e:
            logger.error("Error sending message: %s", e)
            raise

    def start_recording(self, call_sid: str, status_callback_url: str) -> str:
        """Start recording a live call. Returns the recording SID; completion is posted to the callback."""
        client = self._require_client()
        try:
            recording = client.calls(call_sid).recordings.create(
                recording_status_callback=status_callback_url,
                recording_status_callback_method="POST",
            )
            logger.info(f"Started recording {recording.sid} on call {call_sid}")
            return recording.sid
        except Exception as e:
            logger.error(f"Error starting recording: {e}")
            raise

    def stop_recording(self, call_sid: str, recording_sid: str) -> None:
        """Stop an in-progress recording. The recording itself is kept and still reaches the recording callback."""
        client = self._require_client()
        try:
            client.calls(call_sid).recordings(recording_sid).update(status="stopped")
            logger.info(f"Stopped recording {recording_sid} on call {call_sid}")
        except Exception as e:
            logger.error(f"Error stopping recording: {e}")
            raise

    def delete_recording(self, recording_sid: str) -> None:
        """Delete a recording at the provider, so retention applies to the provider's copy too."""
        client = self._require_client()
        try:
            client.recordings(recording_sid).delete()
            logger.info(f"Deleted recording {recording_sid}")
        except Exception as e:
            logger.error(f"Error deleting recording: {e}")
            raise

    def get_call(self, call_sid: str):
        """Get call details"""
        client = self._require_client()
        try:
            call = client.calls(call_sid).fetch()
            return {
                "sid": call.sid,
                "status": call.status,
                "from": call.from_,
                "to": call.to,
                "duration": call.duration,
                "start_time": call.start_time,
                "end_time": call.end_time,
            }
        except Exception as e:
            logger.error(f"Error fetching call: {e}")
            raise

    def transfer_call(self, call_sid: str, to_number: str):
        """Transfer an active call"""
        client = self._require_client()
        try:
            twiml = VoiceResponse()
            twiml.dial(to_number)

            client.calls(call_sid).update(twiml=str(twiml))
            logger.info(f"Transferred call {call_sid} to {to_number}")
        except Exception as e:
            logger.error(f"Error transferring call: {e}")
            raise

    def hangup_call(self, call_sid: str):
        """Hang up a call"""
        client = self._require_client()
        try:
            client.calls(call_sid).update(status="completed")
            logger.info(f"Hung up call {call_sid}")
        except Exception as e:
            logger.error(f"Error hanging up call: {e}")
            raise

    def get_recording(self, recording_sid: str) -> str:
        """Get recording URL"""
        client = self._require_client()
        try:
            recording = client.recordings(recording_sid).fetch()
            return f"https://api.twilio.com{recording.uri}?format=mp3"
        except Exception as e:
            logger.error(f"Error fetching recording: {e}")
            raise

    def create_twiml_for_ai_call(self, callback_url: str) -> str:
        """Create TwiML for AI-handled call"""
        twiml = VoiceResponse()
        twiml.gather(
            num_digits=1,
            timeout=5,
            action=callback_url
        )
        twiml.say("Thank you for calling")
        return str(twiml)

    def buy_phone_number(self, country_code: str = "US") -> dict:
        """Search and buy available phone number"""
        client = self._require_client()
        try:
            available_numbers = client.available_phone_numbers(
                country_code
            ).local.stream(area_code="415", limit=1)

            number = next(available_numbers)
            purchased = client.incoming_phone_numbers.create(
                phone_number=number.phone_number,
                friendly_name="VoiceDesk AI Number"
            )

            logger.info(f"Purchased phone number {purchased.phone_number}")
            return {
                "phone_number": purchased.phone_number,
                "sid": purchased.sid,
            }
        except Exception as e:
            logger.error(f"Error buying phone number: {e}")
            raise
