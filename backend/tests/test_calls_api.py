from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.services import call_lifecycle
from tests.support import FakeTwilio, Seed, connect_twilio


def test_list_calls_filters_by_status_and_paginates(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-calls-list")
    headers = Seed.headers(owner["access_token"])
    seed.call(owner["tenant_id"], status="completed")
    seed.call(owner["tenant_id"], status="completed")
    seed.call(owner["tenant_id"], status="missed")
    seed.call(seed.tenant("other-calls-list"), status="completed")

    everything = client.get("/api/v1/calls", headers=headers).json()
    missed = client.get("/api/v1/calls", params={"status": "missed"}, headers=headers).json()
    paged = client.get("/api/v1/calls", params={"page": 2, "page_size": 2}, headers=headers).json()

    assert everything["total"] == 3
    assert [call["status"] for call in missed["items"]] == ["missed"]
    assert len(paged["items"]) == 1


def test_filtered_total_counts_only_the_calls_that_match(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-calls-total")
    headers = Seed.headers(owner["access_token"])
    seed.call(owner["tenant_id"], status="completed")
    seed.call(owner["tenant_id"], status="completed")
    seed.call(owner["tenant_id"], status="missed")

    missed = client.get("/api/v1/calls", params={"status": "missed"}, headers=headers).json()

    assert missed["total"] == 1
    assert len(missed["items"]) == 1


def test_get_call_returns_404_for_unknown_and_foreign_ids_alike(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-call-get")
    other = seed.owner("other-call-get")
    own_id = seed.call(owner["tenant_id"])
    foreign_id = seed.call(other["tenant_id"])
    headers = Seed.headers(owner["access_token"])

    own = client.get(f"/api/v1/calls/{own_id}", headers=headers)
    unknown = client.get(f"/api/v1/calls/{uuid4()}", headers=headers)
    foreign = client.get(f"/api/v1/calls/{foreign_id}", headers=headers)

    assert own.status_code == 200
    assert own.json()["status"] == "completed"
    assert unknown.status_code == foreign.status_code == 404
    assert unknown.json() == foreign.json() == {"detail": "Call not found"}


def test_receptionist_updates_call_outcome(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-call-update")
    call_id = seed.call(owner["tenant_id"])
    receptionist = seed.login(seed.member(owner["tenant_id"], "receptionist", "acme-call-update"))

    response = client.put(
        f"/api/v1/calls/{call_id}",
        json={"summary": "Booked a consultation", "call_outcome": "booked"},
        headers=Seed.headers(receptionist),
    )

    assert response.status_code == 200
    assert response.json()["summary"] == "Booked a consultation"


def test_update_unknown_call_returns_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-call-update-404")

    response = client.put(
        f"/api/v1/calls/{uuid4()}",
        json={"summary": "x"},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 404


def test_viewer_cannot_update_calls(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-call-viewer")
    call_id = seed.call(owner["tenant_id"])
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-call-viewer"))

    response = client.put(f"/api/v1/calls/{call_id}", json={"summary": "x"}, headers=Seed.headers(viewer))

    assert response.status_code == 403


def test_transfer_marks_the_call_transferred_once_twilio_accepts(
    client: TestClient, seed: Seed, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = seed.owner("acme-call-transfer")
    call_sid = "CA" + "7" * 32
    call_id = seed.call(owner["tenant_id"], status="connected", call_sid=call_sid)
    connect_twilio(client, owner)
    provider = FakeTwilio()
    provider.install(monkeypatch, call_lifecycle)
    headers = Seed.headers(owner["access_token"])

    response = client.post(
        f"/api/v1/calls/{call_id}/transfer",
        params={"to_number": "+15550199"},
        headers=headers,
    )
    fetched = client.get(f"/api/v1/calls/{call_id}", headers=headers).json()

    assert response.status_code == 200
    assert response.json() == {"status": "transferred", "call_id": str(call_id)}
    assert fetched["status"] == "transferred"
    assert provider.transfers == [(call_sid, "+15550199")]


def test_transfer_unknown_call_returns_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-call-transfer-404")

    response = client.post(
        f"/api/v1/calls/{uuid4()}/transfer",
        params={"to_number": "+15550199"},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Call not found"}


def test_transcript_returns_stored_transcript_and_summary(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-call-transcript")
    headers = Seed.headers(owner["access_token"])
    call_id = seed.call(owner["tenant_id"])
    client.put(
        f"/api/v1/calls/{call_id}",
        json={"transcript": "Hello, I would like a consultation.", "summary": "Consultation request"},
        headers=headers,
    )

    response = client.get(f"/api/v1/calls/{call_id}/transcript", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["transcript"] == "Hello, I would like a consultation."
    assert body["summary"] == "Consultation request"
    assert body["sentiment"] is None


def test_transcript_for_unknown_call_returns_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-call-transcript-404")

    response = client.get(f"/api/v1/calls/{uuid4()}/transcript", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 404
