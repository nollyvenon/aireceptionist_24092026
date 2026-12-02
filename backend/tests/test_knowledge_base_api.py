from uuid import uuid4

from fastapi.testclient import TestClient

from tests.support import Seed


def test_owner_adds_a_document_to_the_knowledge_base(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-kb-create")

    response = client.post(
        "/api/v1/knowledge-base",
        json={
            "title": "Opening hours",
            "content": "Monday to Friday, 9am to 5pm",
            "document_type": "faq",
            "tags": ["hours"],
        },
        headers=Seed.headers(owner["access_token"]),
    )

    body = response.json()
    assert response.status_code == 200
    assert body["title"] == "Opening hours"
    assert body["document_type"] == "faq"
    assert body["is_indexed"] is False
    assert body["tags"] == ["hours"]


def test_list_documents_paginates_within_the_workspace(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-kb-list")
    headers = Seed.headers(owner["access_token"])
    for title in ["Hours", "Pricing", "Parking"]:
        seed.document(owner["tenant_id"], title)
    seed.document(seed.tenant("other-kb-list"), "Outsider")

    first = client.get("/api/v1/knowledge-base", params={"page_size": 2}, headers=headers).json()
    second = client.get("/api/v1/knowledge-base", params={"page_size": 2, "page": 2}, headers=headers).json()

    assert first["total"] == 3
    assert len(first["items"]) == 2
    assert len(second["items"]) == 1


def test_get_document_returns_404_for_unknown_and_foreign_ids_alike(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-kb-get")
    other = seed.owner("other-kb-get")
    own_id = seed.document(owner["tenant_id"], "Hours")
    foreign_id = seed.document(other["tenant_id"], "Outsider")
    headers = Seed.headers(owner["access_token"])

    own = client.get(f"/api/v1/knowledge-base/{own_id}", headers=headers)
    unknown = client.get(f"/api/v1/knowledge-base/{uuid4()}", headers=headers)
    foreign = client.get(f"/api/v1/knowledge-base/{foreign_id}", headers=headers)

    assert own.status_code == 200
    assert own.json()["title"] == "Hours"
    assert unknown.status_code == foreign.status_code == 404
    assert unknown.json() == foreign.json() == {"detail": "Document not found"}


def test_viewer_cannot_add_documents(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-kb-viewer")
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-kb-viewer"))

    response = client.post(
        "/api/v1/knowledge-base",
        json={"title": "Blocked", "document_type": "faq"},
        headers=Seed.headers(viewer),
    )

    assert response.status_code == 403


def test_manager_deletes_a_document(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-kb-delete")
    document_id = seed.document(owner["tenant_id"], "Old pricing")
    manager = seed.login(seed.member(owner["tenant_id"], "manager", "acme-kb-delete"))

    deleted = client.delete(f"/api/v1/knowledge-base/{document_id}", headers=Seed.headers(manager))
    gone = client.get(f"/api/v1/knowledge-base/{document_id}", headers=Seed.headers(manager))

    assert deleted.json() == {"status": "deleted"}
    assert gone.status_code == 404


def test_receptionist_cannot_delete_documents(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-kb-delete-role")
    document_id = seed.document(owner["tenant_id"])
    receptionist = seed.login(seed.member(owner["tenant_id"], "receptionist", "acme-kb-delete-role"))

    response = client.delete(f"/api/v1/knowledge-base/{document_id}", headers=Seed.headers(receptionist))

    assert response.status_code == 403


def test_delete_unknown_document_returns_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-kb-delete-404")

    response = client.delete(f"/api/v1/knowledge-base/{uuid4()}", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 404
    assert response.json() == {"detail": "Document not found"}
