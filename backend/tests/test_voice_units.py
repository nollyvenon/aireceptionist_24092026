"""Pure voice logic: turn decisions, answers from documents, TwiML, business hours and phone numbers."""

from datetime import datetime, timezone
from xml.etree import ElementTree

import pytest
from pydantic import ValidationError

from app.schemas.receptionist import BusinessHours, ReceptionistSettings
from app.services.business_hours import is_open
from app.services.phone import lookup_variants, normalize_e164
from app.services.voice_receptionist import (
    MAX_ANSWER_CHARACTERS,
    TurnDecision,
    answer_from_documents,
    classify_turn,
    gather_speech,
    not_in_service,
    say_and_dial,
    say_and_hangup,
)

MONDAY_10_UTC = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)


def _decide(speech: str, **overrides) -> TurnDecision:
    options = {"escalation_keywords": [], "can_transfer": True, "can_book": True, "can_qualify": True}
    options.update(overrides)
    return classify_turn(speech, **options)


@pytest.mark.parametrize(
    ("speech", "intent"),
    [
        ("", "silence"),
        ("   ", "silence"),
        ("Bye for now", "goodbye"),
        ("No thanks, that's all", "goodbye"),
        ("I need a human please", "handoff"),
        ("Can I speak to someone?", "handoff"),
        ("I'd like to book an appointment on Friday", "appointment"),
        ("Please reschedule my visit", "appointment"),
        ("I'm interested in pricing", "lead"),
        ("Call me back about the quote", "lead"),
        ("What time do you open?", "question"),
    ],
)
def test_each_kind_of_turn_is_classified(speech: str, intent: str) -> None:
    assert _decide(speech).intent == intent


def test_goodbye_takes_precedence_over_a_handoff_request() -> None:
    assert _decide("goodbye, I don't need a human").intent == "goodbye"


def test_escalation_keywords_hand_off_when_transfer_is_allowed() -> None:
    assert _decide("This is an emergency", escalation_keywords=["emergency"]).intent == "handoff"


def test_blank_escalation_keywords_are_ignored() -> None:
    assert _decide("hello there", escalation_keywords=[" "]).intent == "question"


def test_handoff_is_not_offered_when_the_agent_cannot_transfer() -> None:
    assert _decide("I need a human", can_transfer=False).intent == "question"


def test_booking_is_not_offered_when_the_agent_cannot_book() -> None:
    assert _decide("book an appointment", can_book=False).intent == "question"


def test_qualifying_is_not_offered_when_the_agent_cannot_qualify() -> None:
    assert _decide("how much does it cost?", can_qualify=False).intent == "question"


def test_a_capitalised_name_is_captured_from_a_lead() -> None:
    assert _decide("My name is Ada Lovelace and I want a quote") == TurnDecision("lead", caller_name="Ada")


def test_a_lowercase_phrase_is_not_taken_as_a_name() -> None:
    assert _decide("this is a problem with my bill") == TurnDecision("question")


def test_an_answer_quotes_the_best_matching_sentences_from_the_document() -> None:
    answer = answer_from_documents(
        "Is parking free?",
        [("Parking", "Parking is free for guests. The garage opens at seven. Bring a ticket.")],
    )

    assert answer is not None
    assert answer.source_title == "Parking"
    assert answer.text.startswith("Parking is free for guests.")


def test_an_answer_uses_the_first_sentence_when_no_sentence_shares_a_term() -> None:
    answer = answer_from_documents("Opening hours?", [("Opening hours", "We open at nine. We close at five.")])

    assert answer is not None
    assert answer.text == "We open at nine."


def test_a_document_with_a_matching_title_but_no_content_gives_no_answer() -> None:
    assert answer_from_documents("Opening hours?", [("Opening hours", "   ")]) is None


def test_no_answer_without_a_shared_term() -> None:
    assert answer_from_documents("Do you accept crypto?", [("Parking", "Parking is free.")]) is None


def test_no_answer_when_the_question_has_only_stopwords() -> None:
    assert answer_from_documents("What is the?", [("Parking", "Parking is free.")]) is None


def test_no_answer_without_documents() -> None:
    assert answer_from_documents("Parking?", []) is None


def test_answers_are_capped_in_length() -> None:
    long_sentence = "Parking " + "is available " * 200 + "."

    answer = answer_from_documents("Parking?", [("Parking", long_sentence)])

    assert answer is not None
    assert len(answer.text) <= MAX_ANSWER_CHARACTERS


def test_gather_listens_for_speech_and_redirects_when_the_caller_is_silent() -> None:
    root = ElementTree.fromstring(gather_speech("https://voice.example/speech?call_id=1", "Hello there"))

    gather = root.find("Gather")
    assert gather is not None
    assert gather.get("input") == "speech"
    assert gather.get("action") == "https://voice.example/speech?call_id=1"
    assert gather.get("method") == "POST"
    assert gather.find("Say").text == "Hello there"
    assert root.find("Redirect").text == "https://voice.example/speech?call_id=1"


def test_saying_and_hanging_up_ends_the_call() -> None:
    root = ElementTree.fromstring(say_and_hangup("Goodbye"))

    assert root.find("Say").text == "Goodbye"
    assert root.find("Hangup") is not None


def test_saying_and_dialling_transfers_to_the_forwarding_number() -> None:
    root = ElementTree.fromstring(say_and_dial("Connecting you", "+15550999"))

    assert root.find("Dial").text == "+15550999"


def test_unknown_numbers_hear_the_same_message() -> None:
    root = ElementTree.fromstring(not_in_service())

    assert root.find("Say").text == "This number is not in service."
    assert root.find("Hangup") is not None


def _hours(**overrides) -> BusinessHours:
    data = {"enabled": True, "timezone": "UTC", "windows": {"mon": [{"start": "09:00", "end": "17:00"}]}}
    data.update(overrides)
    return BusinessHours.model_validate(data)


def test_hours_switched_off_mean_always_open() -> None:
    assert is_open(BusinessHours(), datetime(2026, 12, 6, 3, 0, tzinfo=timezone.utc)) is True


def test_open_inside_a_window_and_closed_outside_it() -> None:
    hours = _hours()

    assert is_open(hours, MONDAY_10_UTC) is True
    assert is_open(hours, datetime(2026, 12, 7, 8, 59, tzinfo=timezone.utc)) is False
    assert is_open(hours, datetime(2026, 12, 7, 17, 0, tzinfo=timezone.utc)) is False  # the end is exclusive


def test_a_day_without_a_window_is_closed() -> None:
    assert is_open(_hours(), datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)) is False  # a Tuesday


def test_times_are_read_in_the_workspace_timezone() -> None:
    # 15:00 UTC on a Monday is 10:00 in New York.
    assert is_open(_hours(timezone="America/New_York"), datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)) is True


def test_a_naive_time_is_treated_as_utc() -> None:
    assert is_open(_hours(), datetime(2026, 12, 7, 10, 0)) is True


def test_the_default_receptionist_settings_are_valid() -> None:
    settings = ReceptionistSettings()

    assert settings.recording_retention_days == 90
    assert settings.max_turns == 12
    assert settings.business_hours.enabled is False


def test_open_hours_need_at_least_one_window() -> None:
    with pytest.raises(ValidationError, match="at least one day"):
        BusinessHours(enabled=True, windows={})


@pytest.mark.parametrize(
    ("windows", "message"),
    [
        ({"funday": [{"start": "09:00", "end": "10:00"}]}, "Unknown day"),
        ({"mon": [{"start": "09:00", "end": "12:00"}, {"start": "11:00", "end": "13:00"}]}, "overlap"),
        ({"mon": [{"start": "17:00", "end": "09:00"}]}, "end after it starts"),
        ({"mon": [{"start": "9:00", "end": "10:00"}]}, "HH:MM"),
        ({"mon": [{"start": f"0{h}:00", "end": f"0{h}:30"} for h in range(5)]}, "At most"),
    ],
)
def test_invalid_business_hours_are_rejected(windows: dict, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        BusinessHours(enabled=True, windows=windows)


def test_an_unknown_timezone_is_rejected() -> None:
    with pytest.raises(ValidationError, match="IANA"):
        BusinessHours(timezone="Mars/Olympus")


def test_retention_outside_its_range_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ReceptionistSettings(recording_retention_days=0)


def test_saved_settings_fill_in_the_rest_with_defaults() -> None:
    settings = ReceptionistSettings.from_tenant_settings({"receptionist": {"max_turns": 5}})

    assert settings.max_turns == 5
    assert settings.recording_retention_days == 90
    assert ReceptionistSettings.from_tenant_settings(None).max_turns == 12


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("+1 (555) 010-0100", "+15550100100"),
        ("00 44 20 7946 0000", "+442079460000"),
        ("  +15550100  ", "+15550100"),
    ],
)
def test_plausible_numbers_are_normalised_to_e164(raw: str, expected: str) -> None:
    assert normalize_e164(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "   ", "15550100", "+1234", "+" + "9" * 16, "call me"])
def test_numbers_that_cannot_be_normalised_are_refused(raw: str | None) -> None:
    assert normalize_e164(raw) is None


def test_lookup_variants_match_with_and_without_the_plus() -> None:
    assert lookup_variants("+15550100") == ["+15550100", "15550100"]
