"""Signing for Twilio webhook requests in tests. A request is signed the way Twilio signs it: over the public URL and form."""

from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

PUBLIC = "https://voice.voicedesk.test"
TOKEN = "f" * 32
CALL_SID = "CA" + "1" * 32
VOICE = "/api/v1/telephony/twilio/voice"


def post_signed(client: TestClient, path: str, params: dict, *, token: str = TOKEN):
    signature = RequestValidator(token).compute_signature(PUBLIC + path, params)
    return client.post(path, data=params, headers={"X-Twilio-Signature": signature})
