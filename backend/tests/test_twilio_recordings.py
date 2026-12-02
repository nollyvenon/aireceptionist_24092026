"""Twilio helpers: webhook signatures, recording downloads that never send credentials elsewhere, and recording calls."""

import asyncio
from types import SimpleNamespace

import httpx
import pytest
from twilio.request_validator import RequestValidator

from app.services import twilio_service
from app.services.provider_errors import ProviderNotConfiguredError
from app.services.twilio_service import (
    TwilioService,
    download_recording_audio,
    validate_webhook_signature,
)

TOKEN = "a" * 32
RECORDING = "https://api.twilio.com/2010-04-01/Accounts/AC1/Recordings/RE1.mp3"


def _download(handler, url: str = RECORDING) -> bytes:
    return asyncio.run(download_recording_audio(url, "AC1", "token", transport=httpx.MockTransport(handler)))


def test_a_signature_made_with_the_workspace_token_is_accepted() -> None:
    params = {"CallSid": "CA1", "From": "+15550123"}
    signature = RequestValidator(TOKEN).compute_signature("https://voice.example/x", params)

    assert validate_webhook_signature(TOKEN, "https://voice.example/x", params, signature) is True


@pytest.mark.parametrize(
    ("token", "signature"),
    [("b" * 32, "placeholder"), ("", "placeholder"), (TOKEN, "")],
)
def test_signatures_are_refused_without_the_right_token_or_header(token: str, signature: str) -> None:
    params = {"CallSid": "CA1"}
    real = RequestValidator(TOKEN).compute_signature("https://voice.example/x", params)
    header = real if signature == "placeholder" else signature

    assert validate_webhook_signature(token, "https://voice.example/x", params, header) is False


def test_the_recording_bytes_are_returned_using_the_workspace_credentials() -> None:
    seen: dict[str, str | None] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["authorization"] = request.headers.get("authorization")
        return httpx.Response(200, content=b"audio-bytes")

    assert _download(handler) == b"audio-bytes"
    assert seen["authorization"] is not None and seen["authorization"].startswith("Basic ")


def test_a_redirect_that_stays_on_the_twilio_api_is_followed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("RE1-final.mp3"):
            return httpx.Response(200, content=b"after-redirect")
        return httpx.Response(
            302, headers={"location": "/2010-04-01/Accounts/AC1/Recordings/RE1-final.mp3?x=1"}
        )

    assert _download(handler) == b"after-redirect"


def test_a_redirect_off_the_twilio_api_is_refused_so_credentials_stay_home() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://media.example.com/RE1.mp3"})

    with pytest.raises(ValueError, match="outside the Twilio API"):
        _download(handler)


def test_a_redirect_loop_is_stopped() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": RECORDING})

    with pytest.raises(ValueError, match="too many times"):
        _download(handler)


@pytest.mark.parametrize("url", ["http://api.twilio.com/x.mp3", "https://evil.example/x.mp3"])
def test_a_recording_address_off_the_twilio_api_is_refused_before_any_request(url: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover - must never run
        raise AssertionError("no request should be made")

    with pytest.raises(ValueError, match="not a Twilio API address"):
        _download(handler, url=url)


def test_an_oversized_recording_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(twilio_service, "MAX_RECORDING_BYTES", 4)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"0123456789")

    with pytest.raises(ValueError, match="maximum size"):
        _download(handler)


def test_a_failed_download_raises_the_http_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    with pytest.raises(httpx.HTTPStatusError):
        _download(handler)


class _Recordings:
    def __init__(self, client: "FakeTwilioClient", call_sid: str) -> None:
        self.client = client
        self.call_sid = call_sid

    def create(self, **options):
        if self.client.fail is not None:
            raise self.client.fail
        self.client.recording_creates.append((self.call_sid, options))
        return SimpleNamespace(sid="RE" + "2" * 32)


class _CallResource:
    def __init__(self, client: "FakeTwilioClient", call_sid: str) -> None:
        self.recordings = _Recordings(client, call_sid)


class _Calls:
    def __init__(self, client: "FakeTwilioClient") -> None:
        self.client = client

    def __call__(self, call_sid: str) -> _CallResource:
        return _CallResource(self.client, call_sid)

    def create(self, **options):
        if self.client.fail is not None:
            raise self.client.fail
        self.client.created_calls.append(options)
        return SimpleNamespace(sid="CA" + "1" * 32)


class _RecordingById:
    def __init__(self, client: "FakeTwilioClient", recording_sid: str) -> None:
        self.client = client
        self.recording_sid = recording_sid

    def delete(self) -> None:
        if self.client.fail is not None:
            raise self.client.fail
        self.client.deleted.append(self.recording_sid)


class FakeTwilioClient:
    """The slice of the Twilio REST client that TwilioService uses."""

    def __init__(self) -> None:
        self.fail: Exception | None = None
        self.created_calls: list[dict] = []
        self.recording_creates: list[tuple[str, dict]] = []
        self.deleted: list[str] = []
        self.calls = _Calls(self)
        self._recording_by_id = lambda recording_sid: _RecordingById(self, recording_sid)

    @property
    def recordings(self):
        return self._recording_by_id


def test_a_call_asks_for_status_callbacks_only_when_a_url_is_given() -> None:
    client = FakeTwilioClient()
    service = TwilioService(client=client)

    service.create_call("+15550100", "+15550123", "https://voice.example/voice")
    service.create_call("+15550100", "+15550124", "https://voice.example/voice", "https://voice.example/status")

    assert "status_callback" not in client.created_calls[0]
    assert client.created_calls[1]["status_callback"] == "https://voice.example/status"
    assert client.created_calls[1]["status_callback_method"] == "POST"


def test_starting_a_recording_returns_the_recording_sid() -> None:
    client = FakeTwilioClient()

    sid = TwilioService(client=client).start_recording("CA1", "https://voice.example/recording")

    assert sid == "RE" + "2" * 32
    assert client.recording_creates == [
        (
            "CA1",
            {
                "recording_status_callback": "https://voice.example/recording",
                "recording_status_callback_method": "POST",
            },
        )
    ]


def test_a_recording_is_deleted_at_the_provider() -> None:
    client = FakeTwilioClient()

    TwilioService(client=client).delete_recording("RE9")

    assert client.deleted == ["RE9"]


def test_provider_failures_while_deleting_are_raised_not_hidden() -> None:
    client = FakeTwilioClient()
    client.fail = RuntimeError("provider down")

    with pytest.raises(RuntimeError, match="provider down"):
        TwilioService(client=client).delete_recording("RE9")


def test_recording_calls_are_refused_without_credentials() -> None:
    service = TwilioService()

    with pytest.raises(ProviderNotConfiguredError):
        service.start_recording("CA1", "https://voice.example/recording")
    with pytest.raises(ProviderNotConfiguredError):
        service.delete_recording("RE9")
