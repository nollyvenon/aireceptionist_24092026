"""Pure CRM logic: lead scoring, forecast arithmetic, CSV parsing and export, and schema rules."""

from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.schemas.crm import ActivityCreate, DealLost, PipelineCreate, PipelineStage, TaskCreate
from app.services.contact_csv import (
    MAX_IMPORT_ROWS,
    ImportFormatError,
    export_contacts_csv,
    parse_contact_csv,
)
from app.services.forecast import distinct_currencies, stage_probability, summarize
from app.services.lead_scoring import MAX_SCORE, score_lead

STAGES = [
    {"key": "new", "name": "New", "probability": 10},
    {"key": "won_stage", "name": "Proposal", "probability": 50},
]


def _deal(stage_key="new", amount=None, probability=10, status="open", currency="USD"):
    return SimpleNamespace(
        stage_key=stage_key,
        amount=None if amount is None else Decimal(amount),
        probability=probability,
        status=status,
        currency=currency,
    )


# ---- lead scoring ----------------------------------------------------------------------------

def test_rule_points_add_up_to_exactly_one_hundred() -> None:
    assert MAX_SCORE == 100


def test_every_rule_is_scored_and_explained() -> None:
    score, factors = score_lead(
        email="a@example.com",
        phone="+1",
        company_name="Acme",
        source="Website_Form",
        last_name="Lovelace",
    )

    assert score == 100
    assert sum(f["points"] for f in factors) == 100


def test_blank_strings_do_not_earn_points() -> None:
    score, factors = score_lead(email="   ", phone="", company_name=None, source="  ", last_name="")

    assert score == 0
    assert factors == []


def test_a_non_intent_source_earns_nothing_by_itself() -> None:
    score, _ = score_lead(email=None, phone=None, company_name=None, source="billboard", last_name=None)

    assert score == 0


# ---- forecast ------------------------------------------------------------------------------

def test_forecast_rounds_weighted_amounts_half_up_to_cents() -> None:
    deals = [_deal(amount="0.05", probability=50)]  # 0.025 -> 0.03

    result = summarize(STAGES, deals)

    assert result["weighted_open_amount"] == Decimal("0.03")


def test_forecast_without_closed_deals_has_no_win_rate() -> None:
    result = summarize(STAGES, [_deal(amount="10")])

    assert result["win_rate_percent"] is None
    assert result["won_deals"] == 0


def test_forecast_win_rate_counts_won_against_closed() -> None:
    deals = [
        _deal(status="won", amount="100", probability=100),
        _deal(status="won", amount="100", probability=100),
        _deal(status="lost", amount="50", probability=0),
    ]

    result = summarize(STAGES, deals)

    assert result["win_rate_percent"] == Decimal("66.7")
    assert result["won_amount"] == Decimal("200.00")
    assert result["lost_amount"] == Decimal("50.00")


def test_forecast_ignores_a_deal_in_a_stage_that_no_longer_exists() -> None:
    result = summarize(STAGES, [_deal(stage_key="removed", amount="500")])

    assert result["open_amount"] == Decimal("500.00")
    assert all(s["open_deals"] == 0 for s in result["by_stage"])


def test_distinct_currencies_and_stage_probability_helpers() -> None:
    assert distinct_currencies([_deal(currency="USD"), _deal(currency="EUR")]) == {"USD", "EUR"}
    assert stage_probability(STAGES, "won_stage") == 50
    assert stage_probability(STAGES, "nope") is None


# ---- CSV parsing and export ---------------------------------------------------------------

def test_parser_accepts_headers_in_any_case_and_with_spaces() -> None:
    text = "First Name,LAST-NAME,Email\nAda,Lovelace,ada@example.com\n"

    result = parse_contact_csv(text)

    assert result.rows[0].values["first_name"] == "Ada"
    assert result.rows[0].values["last_name"] == "Lovelace"
    assert result.rows[0].values["email"] == "ada@example.com"
    assert result.invalid == []


def test_parser_skips_fully_blank_lines() -> None:
    result = parse_contact_csv("first_name\nAda\n\n   \nGrace\n")

    assert result.total_rows == 2
    assert [r.values["first_name"] for r in result.rows] == ["Ada", "Grace"]


def test_parser_pads_short_rows_and_treats_missing_cells_as_empty() -> None:
    result = parse_contact_csv("first_name,email,phone\nAda\n")

    assert result.rows[0].values["email"] is None
    assert result.rows[0].values["phone"] is None


def test_parser_rejects_a_file_with_no_header_row() -> None:
    with pytest.raises(ImportFormatError, match="empty"):
        parse_contact_csv("")


def test_parser_rejects_a_row_count_over_the_limit() -> None:
    text = "first_name\n" + "x\n" * (MAX_IMPORT_ROWS + 1)

    with pytest.raises(ImportFormatError, match="at most"):
        parse_contact_csv(text)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("first_name,email\nAda,a@x.io\n", None),
        ("first_name\n" + "A" * 101 + "\n", "first_name is longer than 100 characters"),
        ("first_name,phone\nAda," + "1" * 21 + "\n", "phone is longer than 20 characters"),
        ("first_name,email\nAda,a@x.io\nGrace,\n", None),
    ],
)
def test_parser_reports_field_problems_per_line(text: str, problem: str | None) -> None:
    result = parse_contact_csv(text)

    if problem is None:
        assert result.invalid == []
    else:
        assert result.invalid == [(2, problem)]


def test_parser_turns_empty_email_into_none_and_keeps_the_row() -> None:
    result = parse_contact_csv("first_name,email\nGrace,\n")

    assert result.rows[0].values["email"] is None


def test_export_quotes_commas_and_renders_tags_and_flags() -> None:
    contact = SimpleNamespace(
        first_name="Ada, Countess",
        last_name=None,
        email="ada@example.com",
        phone=None,
        job_title="Engineer",
        lead_status="qualified",
        tags=["vip", "early"],
        is_active=False,
        created_at=datetime(2026, 1, 2, 3, 4, 5),
    )

    text = export_contacts_csv([contact])

    assert text.startswith("first_name,last_name,email,phone,job_title,lead_status,tags,is_active,created_at\r\n")
    assert '"Ada, Countess",,ada@example.com,,Engineer,qualified,vip;early,false,2026-01-02T03:04:05' in text


def test_export_of_nothing_is_just_the_header() -> None:
    assert export_contacts_csv([]) == "first_name,last_name,email,phone,job_title,lead_status,tags,is_active,created_at\r\n"


def test_export_handles_missing_tags_and_timestamps() -> None:
    contact = SimpleNamespace(
        first_name="Ada", last_name=None, email=None, phone=None, job_title=None,
        lead_status=None, tags=None, is_active=True, created_at=None,
    )

    text = export_contacts_csv([contact])

    assert text.splitlines()[1] == "Ada,,,,,,,true,"


# ---- schema rules --------------------------------------------------------------------------

def test_pipeline_stage_keys_must_be_unique() -> None:
    with pytest.raises(ValidationError, match="unique"):
        PipelineCreate(
            name="Sales",
            stages=[PipelineStage(key="a", name="A", probability=1), PipelineStage(key="a", name="B", probability=2)],
        )


def test_deal_loss_reason_cannot_be_blank() -> None:
    with pytest.raises(ValidationError):
        DealLost(reason="   ")


def test_task_due_time_with_an_offset_is_converted_to_naive_utc() -> None:
    task = TaskCreate(title="Call", due_at="2027-05-01T09:00:00+01:00")

    assert task.due_at == datetime(2027, 5, 1, 8, 0, 0)


def test_task_title_cannot_be_blank() -> None:
    with pytest.raises(ValidationError):
        TaskCreate(title="  ")


def test_activity_kind_must_be_manually_recordable() -> None:
    with pytest.raises(ValidationError):
        ActivityCreate(kind="system", subject="x")


def test_activity_body_only_is_accepted() -> None:
    activity = ActivityCreate(kind="note", body="Left a voicemail")

    assert activity.body == "Left a voicemail"
