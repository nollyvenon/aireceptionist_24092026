from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse
from app.config import settings
import logging

logger = logging.getLogger(__name__)


class TwilioService:
    def __init__(self):
        self.client = Client(
            settings.TWILIO_ACCOUNT_SID,
            settings.TWILIO_AUTH_TOKEN
        )
        self.account_sid = settings.TWILIO_ACCOUNT_SID

    def create_call(self, from_number: str, to_number: str, twiml_url: str) -> str:
        """Create an outbound call"""
        try:
            call = self.client.calls.create(
                to=to_number,
                from_=from_number,
                url=twiml_url,
            )
            logger.info(f"Created call {call.sid}")
            return call.sid
        except Exception as e:
            logger.error(f"Error creating call: {e}")
            raise

    def get_call(self, call_sid: str):
        """Get call details"""
        try:
            call = self.client.calls(call_sid).fetch()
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
        try:
            twiml = VoiceResponse()
            twiml.dial(to_number)

            self.client.calls(call_sid).update(twiml=str(twiml))
            logger.info(f"Transferred call {call_sid} to {to_number}")
        except Exception as e:
            logger.error(f"Error transferring call: {e}")
            raise

    def hangup_call(self, call_sid: str):
        """Hang up a call"""
        try:
            self.client.calls(call_sid).update(status="completed")
            logger.info(f"Hung up call {call_sid}")
        except Exception as e:
            logger.error(f"Error hanging up call: {e}")
            raise

    def get_recording(self, recording_sid: str) -> str:
        """Get recording URL"""
        try:
            recording = self.client.recordings(recording_sid).fetch()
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
        try:
            available_numbers = self.client.available_phone_numbers(
                country_code
            ).local.stream(area_code="415", limit=1)

            number = next(available_numbers)
            purchased = self.client.incoming_phone_numbers.create(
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
