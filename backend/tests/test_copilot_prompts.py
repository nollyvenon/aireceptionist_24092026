"""The copilot accepts only replies in the shape its instructions ask for."""

import json

import pytest

from app.services.copilot_prompts import (
    MAX_RATIONALE_CHARACTERS,
    MAX_SMS_CHARACTERS,
    MAX_SUGGESTIONS,
    MAX_SUMMARY_CHARACTERS,
    MAX_TITLE_CHARACTERS,
    CopilotOutputError,
    parse_next_actions,
    parse_reply_draft,
    parse_summary,
)


def test_next_actions_are_read_from_fenced_json() -> None:
    raw = '```json\n{"suggestions": [{"title": "Call back", "rationale": "Asked for a quote.", "channel": "call"}]}\n```'

    assert parse_next_actions(raw) == [
        {"title": "Call back", "rationale": "Asked for a quote.", "channel": "call"}
    ]


def test_at_most_three_suggestions_are_kept() -> None:
    items = [{"title": f"Step {n}", "rationale": "r", "channel": "task"} for n in range(6)]

    result = parse_next_actions(json.dumps({"suggestions": items}))

    assert len(result) == MAX_SUGGESTIONS
    assert result[-1]["title"] == f"Step {MAX_SUGGESTIONS - 1}"


def test_unknown_channels_become_none_and_blank_titles_are_skipped() -> None:
    raw = json.dumps(
        {
            "suggestions": [
                "not an object",
                {"title": "   ", "rationale": "no title", "channel": "sms"},
                {"title": "Send a link", "rationale": "Still undecided.", "channel": "carrier pigeon"},
                {"title": "Email pricing", "channel": None},
            ]
        }
    )

    assert parse_next_actions(raw) == [
        {"title": "Send a link", "rationale": "Still undecided.", "channel": "none"},
        {"title": "Email pricing", "rationale": "", "channel": "none"},
    ]


def test_long_titles_and_rationales_are_cut_to_their_limits() -> None:
    raw = json.dumps(
        {"suggestions": [{"title": "T" * 500, "rationale": "R" * 900, "channel": "email"}]}
    )

    (suggestion,) = parse_next_actions(raw)

    assert len(suggestion["title"]) == MAX_TITLE_CHARACTERS
    assert len(suggestion["rationale"]) == MAX_RATIONALE_CHARACTERS


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "not json at all",
        "[1, 2, 3]",
        '{"suggestions": "none"}',
        '{"suggestions": []}',
        '{"suggestions": [{"title": ""}]}',
    ],
)
def test_next_actions_that_are_not_usable_are_refused(raw: str | None) -> None:
    with pytest.raises(CopilotOutputError):
        parse_next_actions(raw)


def test_a_summary_is_plain_text_and_is_cut_to_its_limit() -> None:
    assert parse_summary("  The caller asked for a Friday visit.  ") == "The caller asked for a Friday visit."
    assert len(parse_summary("S" * (MAX_SUMMARY_CHARACTERS + 50))) == MAX_SUMMARY_CHARACTERS


@pytest.mark.parametrize("raw", [None, "", "   ", "```   ```"])
def test_an_empty_summary_is_refused(raw: str | None) -> None:
    with pytest.raises(CopilotOutputError, match="empty"):
        parse_summary(raw)


def test_an_email_draft_needs_a_subject_and_keeps_it() -> None:
    raw = json.dumps({"subject": "  Your visit  ", "body": "  Hello there.  "})

    assert parse_reply_draft(raw, "email") == {"subject": "Your visit", "body": "Hello there."}


def test_an_email_draft_without_a_subject_is_refused() -> None:
    with pytest.raises(CopilotOutputError, match="subject"):
        parse_reply_draft(json.dumps({"subject": "  ", "body": "Hello."}), "email")


def test_an_email_draft_that_is_too_long_is_refused() -> None:
    raw = json.dumps({"subject": "Hi", "body": "x" * 20001})

    with pytest.raises(CopilotOutputError, match="too long for an email"):
        parse_reply_draft(raw, "email")


@pytest.mark.parametrize("channel", ["sms", "whatsapp"])
def test_a_text_draft_has_an_empty_subject_and_respects_the_length_limit(channel: str) -> None:
    assert parse_reply_draft(json.dumps({"subject": "ignored", "body": "See you Friday."}), channel) == {
        "subject": "",
        "body": "See you Friday.",
    }
    with pytest.raises(CopilotOutputError, match="too long for a text message"):
        parse_reply_draft(json.dumps({"body": "x" * (MAX_SMS_CHARACTERS + 1)}), channel)


def test_a_draft_without_message_text_is_refused() -> None:
    with pytest.raises(CopilotOutputError, match="no message text"):
        parse_reply_draft(json.dumps({"subject": "Hi", "body": " "}), "email")


def test_a_non_text_subject_on_a_text_draft_is_treated_as_empty() -> None:
    assert parse_reply_draft(json.dumps({"subject": 7, "body": "Hello"}), "sms") == {"subject": "", "body": "Hello"}


def test_a_draft_that_is_not_a_json_object_is_refused() -> None:
    with pytest.raises(CopilotOutputError, match="not valid JSON"):
        parse_reply_draft("Sure! Here is a draft.", "sms")
    with pytest.raises(CopilotOutputError, match="not a JSON object"):
        parse_reply_draft("[]", "sms")
