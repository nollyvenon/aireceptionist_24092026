"""Personal data is tokenized before a prompt leaves the system, and restored in the reply for staff."""

import pytest

from app.services.pii_redaction import PiiRedactor, luhn_valid


def test_email_addresses_become_tokens_and_are_restored() -> None:
    redactor = PiiRedactor()

    prompt = redactor.redact("Write to ada.lovelace@example.co.uk about Friday.")

    assert "ada.lovelace" not in prompt
    assert "[EMAIL_1]" in prompt
    assert redactor.restore(prompt) == "Write to ada.lovelace@example.co.uk about Friday."
    assert redactor.counts == {"EMAIL": 1}


def test_phone_numbers_in_common_formats_are_redacted() -> None:
    redactor = PiiRedactor()

    prompt = redactor.redact("Call +44 7700 900123 or (555) 123-4567 or 555.987.6543 today.")

    assert "7700" not in prompt
    assert "123-4567" not in prompt
    assert "987.6543" not in prompt
    assert prompt.count("[PHONE_") == 3
    assert redactor.counts == {"PHONE": 3}


def test_dates_amounts_and_short_numbers_are_left_alone() -> None:
    redactor = PiiRedactor()
    text = "Booked for 2026-12-04 at 10:30, budget £1,250.00, room 12, year 2026."

    assert redactor.redact(text) == text
    assert redactor.counts == {}


def test_card_numbers_that_pass_the_luhn_check_are_redacted() -> None:
    redactor = PiiRedactor()

    prompt = redactor.redact("Card 4111 1111 1111 1111 was declined.")

    assert "4111" not in prompt
    assert "[CARD_1]" in prompt
    assert redactor.counts == {"CARD": 1}


def test_card_shaped_numbers_that_fail_the_luhn_check_are_not_treated_as_cards() -> None:
    redactor = PiiRedactor()

    # Sixteen digits that fail Luhn are still long digit runs, so they are treated as phone-like and redacted.
    prompt = redactor.redact("Reference 4111111111111112")

    assert "[CARD" not in prompt
    assert redactor.counts == {"PHONE": 1}


def test_us_social_security_numbers_are_redacted() -> None:
    redactor = PiiRedactor()

    prompt = redactor.redact("Verify with 123-45-6789 please.")

    assert "123-45-6789" not in prompt
    assert "[SSN_1]" in prompt
    assert redactor.counts == {"SSN": 1}


def test_known_names_match_case_insensitively_on_word_boundaries() -> None:
    redactor = PiiRedactor([("PERSON", "Ada"), ("PERSON", "Lovelace")])

    prompt = redactor.redact("ada lovelace asked; Adam was not involved.")

    assert "ada lovelace" not in prompt.lower()
    assert prompt == "[PERSON_1] [PERSON_2] asked; Adam was not involved."
    assert redactor.counts == {"PERSON": 2}


def test_longer_known_values_win_over_their_parts() -> None:
    redactor = PiiRedactor([("PERSON", "Ada"), ("PERSON", "Ada Lovelace")])

    prompt = redactor.redact("Ada Lovelace called.")

    assert prompt == "[PERSON_1] called."
    assert redactor.restore(prompt) == "Ada Lovelace called."


def test_the_same_value_always_gets_the_same_token_and_different_values_do_not() -> None:
    redactor = PiiRedactor([("PERSON", "Ada")])

    prompt = redactor.redact("Ada spoke to Ada and to Grace at grace@example.com.")

    assert prompt.count("[PERSON_1]") == 2
    assert "[EMAIL_1]" in prompt
    assert redactor.counts == {"PERSON": 2, "EMAIL": 1}


def test_a_known_phone_written_with_other_spacing_gets_the_same_token() -> None:
    redactor = PiiRedactor([("PHONE", "07700 900123")])

    prompt = redactor.redact("Ring 07700 900123 or 07700900123 today.")

    assert prompt == "Ring [PHONE_1] or [PHONE_1] today."
    assert redactor.restore(prompt) == "Ring 07700 900123 or 07700 900123 today."


def test_blank_and_missing_known_values_are_ignored() -> None:
    redactor = PiiRedactor([("PERSON", None), ("PERSON", "  "), ("PERSON", "A"), ("EMAIL", "")])

    assert redactor.redact("A quick note.") == "A quick note."
    assert redactor.counts == {}


def test_known_organisations_are_redacted() -> None:
    redactor = PiiRedactor([("ORGANISATION", "Globex Corporation")])

    prompt = redactor.redact("Globex Corporation wants a quote.")

    assert prompt == "[ORGANISATION_1] wants a quote."


def test_restore_leaves_tokens_it_does_not_know_and_plain_text_alone() -> None:
    redactor = PiiRedactor([("PERSON", "Ada")])
    redactor.redact("Ada")

    assert redactor.restore("Hi [PERSON_1], see [PERSON_9] and [Other_1].") == "Hi Ada, see [PERSON_9] and [Other_1]."


def test_restore_payload_walks_nested_structures_and_keeps_non_text() -> None:
    redactor = PiiRedactor([("PERSON", "Ada")])
    redactor.redact("Ada")

    payload = {
        "title": "Call [PERSON_1]",
        "items": ["[PERSON_1] again", 3, None, {"note": "[PERSON_1]"}],
        "flag": True,
    }

    assert redactor.restore_payload(payload) == {
        "title": "Call Ada",
        "items": ["Ada again", 3, None, {"note": "Ada"}],
        "flag": True,
    }


@pytest.mark.parametrize(
    ("digits", "expected"),
    [("4111111111111111", True), ("4111111111111112", False), ("79927398713", True), ("0", True)],
)
def test_luhn_checksum(digits: str, expected: bool) -> None:
    assert luhn_valid(digits) is expected


def test_a_prompt_with_no_personal_values_is_unchanged_and_counts_nothing() -> None:
    redactor = PiiRedactor([("PERSON", "Ada")])
    text = "Status: qualified. Score: 80. Source: referral."

    assert redactor.redact(text) == text
    assert redactor.counts == {}


def test_a_timestamp_with_a_time_is_not_taken_for_a_phone_number() -> None:
    redactor = PiiRedactor([])
    text = "Created: 2026-11-01 09:00. Stage changed 2026-11-20T09:00:00. Ring +44 7700 900123."

    redacted = redactor.redact(text)

    assert "Created: 2026-11-01 09:00." in redacted
    assert "2026-11-20T09:00:00" in redacted
    assert redacted.endswith("Ring [PHONE_1].")
