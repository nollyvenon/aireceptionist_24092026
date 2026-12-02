"""Service clients run on the workspace's own credentials and refuse to run without them."""

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from openai import OpenAI

from app.services.ai_service import AIService
from app.services.provider_errors import ProviderNotConfiguredError
from app.services.tts_service import TTSService
from app.services.twilio_service import TwilioService

SID = "AC" + "a" * 32
TOKEN = "b" * 32
OPENAI_KEY = "sk-" + "c" * 24
ELEVEN_KEY = "d" * 24
VOICE_PATH = "/v1/text-to-speech/21m00Tcm4TlvDq8ikWAM"


def _chat(content: str) -> SimpleNamespace:
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def _client_returning_text(content: str) -> MagicMock:
    client = MagicMock()
    client.chat.completions.create.return_value = _chat(content)
    return client


# ---------------------------------------------------------------- OpenAI


def test_constructing_the_ai_service_never_needs_a_key() -> None:
    assert AIService().client is None


def test_calls_without_a_workspace_key_are_refused_rather_than_masked() -> None:
    service = AIService()

    with pytest.raises(ProviderNotConfiguredError, match="OpenAI is not connected"):
        service.generate_response([], "system")
    with pytest.raises(ProviderNotConfiguredError):
        service.extract_intent("book a visit")
    with pytest.raises(ProviderNotConfiguredError):
        service.create_embeddings("text")


def test_a_workspace_key_builds_an_openai_client() -> None:
    assert isinstance(AIService(api_key=OPENAI_KEY).client, OpenAI)


def test_generate_response_returns_the_model_text_with_the_system_prompt_first() -> None:
    client = _client_returning_text("Hi there")

    reply = AIService(client=client).generate_response([{"role": "user", "content": "hi"}], "be brief")

    assert reply == "Hi there"
    assert client.chat.completions.create.call_args.kwargs["messages"][0] == {
        "role": "system",
        "content": "be brief",
    }


def test_generate_response_reraises_provider_errors() -> None:
    client = MagicMock()
    client.chat.completions.create.side_effect = RuntimeError("upstream down")

    with pytest.raises(RuntimeError, match="upstream down"):
        AIService(client=client).generate_response([], "system")


def test_transcription_returns_the_text_of_the_recording(tmp_path: Path) -> None:
    audio = tmp_path / "call.wav"
    audio.write_bytes(b"RIFF")
    client = MagicMock()
    client.audio.transcriptions.create.return_value = SimpleNamespace(text="Book a visit")

    assert AIService(client=client).transcribe_audio(str(audio)) == {"text": "Book a visit", "language": "en"}


def test_transcription_of_a_missing_file_is_reraised(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        AIService(client=MagicMock()).transcribe_audio(str(tmp_path / "missing.wav"))


def test_single_and_batch_embeddings_return_their_vectors() -> None:
    client = MagicMock()
    service = AIService(client=client)
    client.embeddings.create.return_value = SimpleNamespace(data=[SimpleNamespace(embedding=[0.1, 0.2])])

    assert service.create_embeddings("text") == [0.1, 0.2]

    client.embeddings.create.return_value = SimpleNamespace(
        data=[SimpleNamespace(embedding=[0.1]), SimpleNamespace(embedding=[0.2])]
    )
    assert service.create_embeddings_batch(["a", "b"]) == [[0.1], [0.2]]


def test_embedding_errors_are_reraised_for_single_and_batch_requests() -> None:
    client = MagicMock()
    client.embeddings.create.side_effect = RuntimeError("quota")
    service = AIService(client=client)

    with pytest.raises(RuntimeError):
        service.create_embeddings("text")
    with pytest.raises(RuntimeError):
        service.create_embeddings_batch(["a"])


def test_extract_intent_parses_json_and_falls_back_on_bad_output_or_errors() -> None:
    client = _client_returning_text('{"intent": "book_appointment"}')
    service = AIService(client=client)
    fallback = {"intent": "unknown", "entities": {}, "sentiment": "neutral"}

    assert service.extract_intent("book") == {"intent": "book_appointment"}

    client.chat.completions.create.return_value = _chat("not json")
    assert service.extract_intent("book") == fallback

    client.chat.completions.create.side_effect = RuntimeError("down")
    assert service.extract_intent("book") == fallback


def test_call_summary_returns_the_text_and_an_empty_string_on_failure() -> None:
    client = _client_returning_text("The caller booked a visit.")
    service = AIService(client=client)

    assert service.generate_call_summary("transcript") == "The caller booked a visit."

    client.chat.completions.create.side_effect = RuntimeError("down")
    assert service.generate_call_summary("transcript") == ""


def test_sentiment_parses_json_and_falls_back_to_neutral_on_failure() -> None:
    client = _client_returning_text('{"sentiment": "positive", "confidence": 0.9}')
    service = AIService(client=client)

    assert service.detect_sentiment("great service") == {"sentiment": "positive", "confidence": 0.9}

    client.chat.completions.create.side_effect = RuntimeError("down")
    assert service.detect_sentiment("great service") == {"sentiment": "neutral", "confidence": 0.0}


def test_lead_qualification_passes_the_criteria_and_falls_back_on_failure() -> None:
    client = _client_returning_text('{"lead_score": 80, "qualification_status": "qualified"}')
    service = AIService(client=client)

    result = service.qualify_lead("We need a quote for 40 seats.", {"seats": "over 20"})

    assert result["lead_score"] == 80
    assert "over 20" in client.chat.completions.create.call_args.kwargs["messages"][0]["content"]

    client.chat.completions.create.side_effect = RuntimeError("down")
    assert service.qualify_lead("hello") == {
        "lead_score": 0,
        "qualification_status": "maybe",
        "next_action": "review_manually",
    }


# ---------------------------------------------------------------- Twilio


def _twilio_fake() -> MagicMock:
    return MagicMock()


def test_twilio_without_credentials_refuses_to_run() -> None:
    with pytest.raises(ProviderNotConfiguredError, match="Twilio is not connected"):
        TwilioService().get_call("CA1")


def test_twilio_builds_a_real_client_from_workspace_credentials() -> None:
    assert TwilioService(SID, TOKEN).client is not None


def test_create_call_returns_the_call_sid() -> None:
    fake = _twilio_fake()
    fake.calls.create.return_value = SimpleNamespace(sid="CA123")

    sid = TwilioService(client=fake).create_call("+15550001", "+15550002", "https://example.com/twiml")

    assert sid == "CA123"
    assert fake.calls.create.call_args.kwargs == {
        "to": "+15550002",
        "from_": "+15550001",
        "url": "https://example.com/twiml",
    }


def test_create_call_reraises_provider_errors() -> None:
    fake = _twilio_fake()
    fake.calls.create.side_effect = RuntimeError("invalid number")

    with pytest.raises(RuntimeError, match="invalid number"):
        TwilioService(client=fake).create_call("+1", "+2", "https://example.com")


def test_get_call_maps_the_call_details() -> None:
    fake = _twilio_fake()
    fake.calls.return_value.fetch.return_value = SimpleNamespace(
        sid="CA1", status="completed", from_="+15550001", to="+15550002",
        duration="12", start_time="start", end_time="end",
    )

    assert TwilioService(client=fake).get_call("CA1") == {
        "sid": "CA1",
        "status": "completed",
        "from": "+15550001",
        "to": "+15550002",
        "duration": "12",
        "start_time": "start",
        "end_time": "end",
    }


def test_get_call_reraises_provider_errors() -> None:
    fake = _twilio_fake()
    fake.calls.side_effect = RuntimeError("call not found")

    with pytest.raises(RuntimeError, match="call not found"):
        TwilioService(client=fake).get_call("CA404")


def test_transfer_call_redirects_the_live_call_to_the_number() -> None:
    fake = _twilio_fake()

    TwilioService(client=fake).transfer_call("CA1", "+15550003")

    assert "<Dial>+15550003</Dial>" in fake.calls.return_value.update.call_args.kwargs["twiml"]


def test_hangup_completes_the_call() -> None:
    fake = _twilio_fake()

    TwilioService(client=fake).hangup_call("CA1")

    fake.calls.return_value.update.assert_called_once_with(status="completed")


def test_transfer_and_hangup_reraise_when_twilio_rejects_the_update() -> None:
    fake = _twilio_fake()
    fake.calls.return_value.update.side_effect = RuntimeError("call already ended")
    service = TwilioService(client=fake)

    with pytest.raises(RuntimeError, match="call already ended"):
        service.transfer_call("CA1", "+15550003")
    with pytest.raises(RuntimeError, match="call already ended"):
        service.hangup_call("CA1")


def test_recording_url_points_at_the_mp3_download() -> None:
    fake = _twilio_fake()
    fake.recordings.return_value.fetch.return_value = SimpleNamespace(
        uri="/2010-04-01/Accounts/AC1/Recordings/RE1.json"
    )

    assert TwilioService(client=fake).get_recording("RE1") == (
        "https://api.twilio.com/2010-04-01/Accounts/AC1/Recordings/RE1.json?format=mp3"
    )


def test_recording_lookup_errors_are_reraised() -> None:
    fake = _twilio_fake()
    fake.recordings.return_value.fetch.side_effect = RuntimeError("not found")

    with pytest.raises(RuntimeError):
        TwilioService(client=fake).get_recording("RE404")


def test_ai_call_twiml_gathers_one_digit_and_greets_the_caller() -> None:
    xml = TwilioService(client=_twilio_fake()).create_twiml_for_ai_call("https://example.com/next")

    assert "<Gather" in xml
    assert 'numDigits="1"' in xml
    assert "Thank you for calling" in xml


def test_buy_phone_number_purchases_the_first_local_match() -> None:
    fake = _twilio_fake()
    fake.available_phone_numbers.return_value.local.stream.return_value = iter(
        [SimpleNamespace(phone_number="+14155550100")]
    )
    fake.incoming_phone_numbers.create.return_value = SimpleNamespace(phone_number="+14155550100", sid="PN1")

    assert TwilioService(client=fake).buy_phone_number() == {"phone_number": "+14155550100", "sid": "PN1"}


def test_buying_fails_loudly_when_no_number_is_available() -> None:
    fake = _twilio_fake()
    fake.available_phone_numbers.return_value.local.stream.return_value = iter([])

    with pytest.raises(StopIteration):
        TwilioService(client=fake).buy_phone_number()


# ---------------------------------------------------------------- ElevenLabs


def _tts(handler, api_key: str = ELEVEN_KEY) -> TTSService:
    return TTSService(api_key=api_key, transport=httpx.MockTransport(handler))


def test_synthesis_returns_the_audio_and_sends_the_workspace_key() -> None:
    seen: list = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=b"MP3DATA")

    audio = asyncio.run(_tts(handler).synthesize("Hello"))

    assert audio == b"MP3DATA"
    assert seen[0].headers["xi-api-key"] == ELEVEN_KEY
    assert seen[0].url.path == VOICE_PATH


def test_synthesis_can_write_the_audio_to_a_file(tmp_path: Path) -> None:
    target = tmp_path / "greeting" / "hello.mp3"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"MP3DATA")

    returned = asyncio.run(_tts(handler).synthesize("Hello", output_path=str(target)))

    assert returned == str(target)
    assert target.read_bytes() == b"MP3DATA"


def test_empty_text_makes_no_request_and_produces_no_audio() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected")

    assert asyncio.run(_tts(handler).synthesize("")) is None


def test_failed_synthesis_raises_with_the_status() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="server error")

    with pytest.raises(Exception, match="status 500"):
        asyncio.run(_tts(handler).synthesize("Hello"))


def test_synthesis_needs_a_workspace_key() -> None:
    with pytest.raises(ProviderNotConfiguredError, match="ElevenLabs is not connected"):
        asyncio.run(TTSService().synthesize("Hello"))


def test_voices_are_listed_and_transport_failures_return_an_empty_list() -> None:
    def ok(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"voices": [{"voice_id": "v1"}]})

    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    assert asyncio.run(_tts(ok).get_voices()) == [{"voice_id": "v1"}]
    assert asyncio.run(_tts(unreachable).get_voices()) == []


def test_listing_voices_needs_a_workspace_key() -> None:
    with pytest.raises(ProviderNotConfiguredError):
        asyncio.run(TTSService().get_voices())


def test_streaming_yields_the_audio_chunks() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"chunk-audio")

    async def collect() -> bytes:
        return b"".join([chunk async for chunk in _tts(handler).stream_audio("Hi")])

    assert asyncio.run(collect()) == b"chunk-audio"


def test_streaming_transport_errors_are_reraised() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    async def collect() -> None:
        async for _ in _tts(handler).stream_audio("Hi"):
            pass

    with pytest.raises(httpx.ConnectError):
        asyncio.run(collect())


def test_streaming_needs_a_workspace_key() -> None:
    async def collect() -> None:
        async for _ in TTSService().stream_audio("Hi"):
            pass

    with pytest.raises(ProviderNotConfiguredError):
        asyncio.run(collect())
