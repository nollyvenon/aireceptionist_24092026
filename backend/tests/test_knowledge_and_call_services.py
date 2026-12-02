"""The knowledge base and call services use the workspace's own AI client, and refuse to run without one."""

from datetime import datetime, timedelta
from uuid import uuid4

import pytest

from app.models.models import Call, KnowledgeBaseDoc
from app.services.call_service import CallService
from app.services.clock import utc_now
from app.services.knowledge_base_service import KnowledgeBaseService
from app.services.provider_errors import ProviderNotConfiguredError
from tests.support import Seed, rows, run_db, update_row


class FakeAI:
    """The workspace's OpenAI client, replaced by deterministic answers."""

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail

    def create_embeddings(self, text: str) -> list[float]:
        if self.fail:
            raise RuntimeError("embedding service down")
        return [float(len(text) % 7 + 1), 1.0]

    def create_embeddings_batch(self, texts: list[str]) -> list[list[float]]:
        return [[float(len(text) % 5 + 1), 1.0] for text in texts]

    def extract_intent(self, transcript: str) -> dict:
        return {"intent": "book", "entities": {"day": "Friday"}}

    def detect_sentiment(self, text: str) -> dict:
        return {"sentiment": "positive"}

    def generate_call_summary(self, transcript: str) -> str:
        return "Caller wants a visit."

    def qualify_lead(self, conversation: str, scoring_criteria: dict | None = None) -> dict:
        return {"lead_score": 80, "qualification_status": "qualified"}


# --- knowledge base -------------------------------------------------------------


def test_adding_a_document_stores_its_chunks_and_embeddings(seed: Seed) -> None:
    tenant = seed.tenant("acme-kb-add")
    content = "Parking is free for visitors. " * 40  # 1,200 characters, which makes three overlapping chunks

    async def work(db):
        service = KnowledgeBaseService(db, tenant, FakeAI())
        document = await service.add_document(
            title="Parking", content=content, document_type="faq", tags=["visitors"]
        )
        return document.id

    document_id = run_db(work)

    (document,) = rows(KnowledgeBaseDoc, KnowledgeBaseDoc.id == document_id)
    assert document.is_indexed is True
    assert document.chunks["count"] == 3
    assert len(document.embeddings["chunks"]) == 3
    assert document.tags == ["visitors"]


def test_adding_a_document_without_openai_is_refused_and_nothing_is_saved(seed: Seed) -> None:
    tenant = seed.tenant("acme-kb-noai")

    with pytest.raises(ProviderNotConfiguredError, match="OpenAI is not connected"):
        run_db(
            lambda db: KnowledgeBaseService(db, tenant).add_document(
                title="Parking", content="Parking is free.", document_type="faq"
            )
        )
    assert rows(KnowledgeBaseDoc) == []


def test_search_returns_the_best_matches_up_to_the_limit(seed: Seed) -> None:
    tenant = seed.tenant("acme-kb-search")
    seed.document(tenant, "Legacy", None)  # a document with no embeddings is skipped, not an error

    async def work(db):
        service = KnowledgeBaseService(db, tenant, FakeAI())
        await service.add_document(title="Parking", content="Parking is free.", document_type="faq")
        await service.add_document(title="Returns", content="Returns within 30 days.", document_type="policy")
        return await service.search("parking", top_k=1)

    results = run_db(work)

    assert len(results) == 1
    assert {"doc_id", "title", "content", "similarity"} <= set(results[0])


def test_search_without_openai_is_refused_rather_than_returning_nothing(seed: Seed) -> None:
    tenant = seed.tenant("acme-kb-search-noai")

    with pytest.raises(ProviderNotConfiguredError):
        run_db(lambda db: KnowledgeBaseService(db, tenant).search("parking"))


def test_a_failing_embedding_service_gives_no_search_results_rather_than_a_crash(seed: Seed) -> None:
    tenant = seed.tenant("acme-kb-search-fail")
    seed.document(tenant, "Parking", "Parking is free.")

    results = run_db(lambda db: KnowledgeBaseService(db, tenant, FakeAI(fail=True)).search("parking"))

    assert results == []


def test_prompt_context_lists_the_documents_it_found(seed: Seed) -> None:
    tenant = seed.tenant("acme-kb-context")

    async def work(db):
        service = KnowledgeBaseService(db, tenant, FakeAI())
        await service.add_document(title="Parking", content="Parking is free.", document_type="faq")
        return await service.get_context_for_prompt("parking")

    assert "Document: Parking" in run_db(work)


def test_prompt_context_is_empty_without_documents(seed: Seed) -> None:
    tenant = seed.tenant("acme-kb-context-empty")

    assert run_db(lambda db: KnowledgeBaseService(db, tenant, FakeAI()).get_context_for_prompt("anything")) == ""


def test_prompt_context_without_openai_is_refused(seed: Seed) -> None:
    tenant = seed.tenant("acme-kb-context-noai")

    with pytest.raises(ProviderNotConfiguredError):
        run_db(lambda db: KnowledgeBaseService(db, tenant).get_context_for_prompt("parking"))


def test_updating_a_document_re_embeds_it_and_missing_documents_are_reported(seed: Seed) -> None:
    tenant = seed.tenant("acme-kb-update")

    async def work(db):
        service = KnowledgeBaseService(db, tenant, FakeAI())
        document = await service.add_document(title="Parking", content="Parking is free.", document_type="faq")
        updated = await service.update_document(
            document.id, title="Car park", content="Car park is paid.", is_indexed=True
        )
        return updated.title, updated.chunks["texts"]

    title, chunks = run_db(work)

    assert title == "Car park"
    assert chunks == ["Car park is paid."]
    with pytest.raises(ValueError, match="Document not found"):
        run_db(lambda db: KnowledgeBaseService(db, tenant, FakeAI()).update_document(uuid4(), title="x"))


def test_deleting_a_document_reports_whether_it_existed(seed: Seed) -> None:
    tenant = seed.tenant("acme-kb-delete")
    document_id = seed.document(tenant, "Parking")

    assert run_db(lambda db: KnowledgeBaseService(db, tenant).delete_document(document_id)) is True
    assert run_db(lambda db: KnowledgeBaseService(db, tenant).delete_document(document_id)) is False


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ([1.0, 0.0], [1.0, 0.0], 1.0),
        ([1.0, 0.0], [0.0, 1.0], 0.0),
        ([1.0, 2.0], [1.0], 0.0),
        ([0.0, 0.0], [1.0, 1.0], 0.0),
    ],
)
def test_similarity_is_cosine_and_zero_when_undefined(first: list, second: list, expected: float) -> None:
    assert KnowledgeBaseService(None, uuid4())._cosine_similarity(first, second) == pytest.approx(expected)


def test_long_text_is_split_into_overlapping_chunks_and_blank_chunks_are_dropped() -> None:
    service = KnowledgeBaseService(None, uuid4())

    assert [len(chunk) for chunk in service._chunk_text("a" * 1000)] == [500, 500, 200]
    assert service._chunk_text("   " * 300) == []


# --- call service -----------------------------------------------------------------


def test_transcript_analysis_fills_intent_sentiment_and_summary(seed: Seed) -> None:
    tenant = seed.tenant("acme-calls-analysis")
    call_id = seed.call(tenant, status="completed")

    call = run_db(
        lambda db: CallService(db, tenant, FakeAI()).process_transcript(call_id, "I'd like a visit on Friday")
    )

    assert call.intent == "book"
    assert call.entities == {"day": "Friday"}
    assert call.sentiment == "positive"
    assert call.summary == "Caller wants a visit."


def test_transcript_analysis_without_openai_is_refused(seed: Seed) -> None:
    tenant = seed.tenant("acme-calls-analysis-noai")
    call_id = seed.call(tenant)

    with pytest.raises(ProviderNotConfiguredError):
        run_db(lambda db: CallService(db, tenant).process_transcript(call_id, "hello"))


def test_lead_qualification_records_the_score_and_outcome(seed: Seed) -> None:
    tenant = seed.tenant("acme-calls-lead")
    call_id = seed.call(tenant)
    update_row(Call, call_id, transcript="I want a quote")

    call = run_db(lambda db: CallService(db, tenant, FakeAI()).qualify_lead_from_call(call_id))

    assert call.lead_score == 80
    assert call.call_outcome == "qualified"


def test_qualification_needs_a_transcript(seed: Seed) -> None:
    tenant = seed.tenant("acme-calls-lead-none")
    call_id = seed.call(tenant)

    with pytest.raises(ValueError, match="transcript not found"):
        run_db(lambda db: CallService(db, tenant, FakeAI()).qualify_lead_from_call(call_id))


def test_a_call_record_can_be_created_updated_and_ended(seed: Seed) -> None:
    tenant = seed.tenant("acme-calls-life")
    number_id = seed.phone_number(tenant, "+15550100")

    async def work(db):
        service = CallService(db, tenant, FakeAI())
        created = await service.create_call("+15550123", "+15550100", number_id, call_sid="CA" + "4" * 32)
        created_status = created.status  # read before the same instance is mutated below
        updated = await service.update_call(created.id, call_outcome="booked", not_a_field="ignored")
        ended = await service.end_call(created.id, recording_url="https://api.twilio.com/r.mp3")
        return created_status, updated.call_outcome, ended.status, ended.recording_url, ended.duration_seconds

    created_status, outcome, ended_status, recording, duration = run_db(work)

    assert created_status == "incoming"
    assert outcome == "booked"
    assert ended_status == "completed"
    assert recording == "https://api.twilio.com/r.mp3"
    assert duration >= 0


def test_unknown_calls_are_reported_as_not_found(seed: Seed) -> None:
    tenant = seed.tenant("acme-calls-missing")
    start = datetime(2026, 12, 7, 10, 0)

    with pytest.raises(ValueError, match="Call not found"):
        run_db(lambda db: CallService(db, tenant, FakeAI()).update_call(uuid4(), call_outcome="x"))
    with pytest.raises(ValueError, match="Call not found"):
        run_db(lambda db: CallService(db, tenant).end_call(uuid4()))
    with pytest.raises(ValueError, match="Call not found"):
        run_db(lambda db: CallService(db, tenant, FakeAI()).process_transcript(uuid4(), "hi"))
    with pytest.raises(ValueError, match="Call or transcript not found"):
        run_db(lambda db: CallService(db, tenant, FakeAI()).qualify_lead_from_call(uuid4()))
    with pytest.raises(ValueError, match="Call not found"):
        run_db(lambda db: CallService(db, tenant).link_to_contact(uuid4(), uuid4()))
    with pytest.raises(ValueError, match="Call not found"):
        run_db(lambda db: CallService(db, tenant).create_appointment_from_call(uuid4(), start, uuid4()))


def test_linking_a_call_needs_a_contact_in_the_same_workspace(seed: Seed) -> None:
    tenant = seed.tenant("acme-calls-link")
    other = seed.tenant("acme-calls-link-other")
    call_id = seed.call(tenant)
    contact_id = seed.contact(tenant)
    foreign_contact = seed.contact(other, "Grace")

    linked = run_db(lambda db: CallService(db, tenant).link_to_contact(call_id, contact_id))

    assert linked.contact_id == contact_id
    with pytest.raises(ValueError, match="Contact not found"):
        run_db(lambda db: CallService(db, tenant).link_to_contact(call_id, foreign_contact))


def test_an_appointment_from_a_call_lasts_an_hour(seed: Seed) -> None:
    tenant = seed.tenant("acme-calls-appt")
    call_id = seed.call(tenant)
    contact_id = seed.contact(tenant)
    start = datetime(2026, 12, 7, 10, 0)

    appointment = run_db(
        lambda db: CallService(db, tenant).create_appointment_from_call(call_id, start, contact_id)
    )

    assert appointment.end_time == start + timedelta(hours=1)
    assert appointment.status == "scheduled"
    (call,) = rows(Call, Call.id == call_id)
    assert call.appointment_scheduled is True


def test_call_analytics_count_the_recent_window_only(seed: Seed) -> None:
    tenant = seed.tenant("acme-analytics")
    seed.call(tenant, status="completed")
    seed.call(tenant, status="completed")
    seed.call(tenant, status="missed")
    seed.call(tenant, status="completed", started_at=utc_now() - timedelta(days=60))

    stats = run_db(lambda db: CallService(db, tenant).get_call_analytics(days=30))

    assert stats["total_calls"] == 3
    assert stats["completed_calls"] == 2
    assert stats["missed_calls"] == 1
    assert stats["answer_rate"] == pytest.approx(66.666, rel=1e-3)
    assert stats["average_duration"] == 0
