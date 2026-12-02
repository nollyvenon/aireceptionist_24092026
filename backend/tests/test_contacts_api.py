from uuid import uuid4

from fastapi.testclient import TestClient

from tests.support import Seed


def _create_contact(client: TestClient, token: str, **fields) -> dict:
    body = {"first_name": "Ada", **fields}
    response = client.post("/api/v1/contacts", json=body, headers=Seed.headers(token))
    assert response.status_code == 200, response.text
    return response.json()


def test_create_contact_returns_the_stored_record(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-contact-create")

    contact = _create_contact(
        client,
        owner["access_token"],
        first_name="Grace",
        email="grace@example.com",
        job_title="CTO",
    )

    assert contact["first_name"] == "Grace"
    assert contact["email"] == "grace@example.com"
    assert contact["job_title"] == "CTO"
    assert contact["lead_score"] == 0
    assert contact["tags"] == []
    assert contact["is_active"] is True


def test_create_contact_requires_a_first_name(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-contact-validation")

    response = client.post(
        "/api/v1/contacts",
        json={"email": "nameless@example.com"},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 422


def test_create_contact_accepts_a_company_from_the_same_workspace(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-contact-company")
    company_id = seed.company(owner["tenant_id"], "Initech")

    contact = _create_contact(client, owner["access_token"], company_id=str(company_id))

    assert contact["first_name"] == "Ada"


def test_list_contacts_paginates_and_stays_inside_the_workspace(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-contact-list")
    for name in ["Ada", "Grace", "Linus"]:
        seed.contact(owner["tenant_id"], first_name=name)
    seed.contact(seed.tenant("other-contact-list"), first_name="Outsider")
    headers = Seed.headers(owner["access_token"])

    first = client.get("/api/v1/contacts", params={"page": 1, "page_size": 2}, headers=headers).json()
    second = client.get("/api/v1/contacts", params={"page": 2, "page_size": 2}, headers=headers).json()

    assert first["total"] == 3
    assert first["page"] == 1
    assert first["page_size"] == 2
    assert len(first["items"]) == 2
    assert len(second["items"]) == 1
    names = sorted(item["first_name"] for item in first["items"] + second["items"])
    assert names == ["Ada", "Grace", "Linus"]


def test_search_matches_name_email_and_phone_case_insensitively(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-contact-search")
    token = owner["access_token"]
    _create_contact(client, token, first_name="Ada", email="ada@analytical.example.com")
    _create_contact(client, token, first_name="Grace", phone="+15550199")
    _create_contact(client, token, first_name="Linus")
    headers = Seed.headers(token)

    def search(term: str) -> list[str]:
        response = client.get("/api/v1/contacts", params={"search": term}, headers=headers)
        return sorted(item["first_name"] for item in response.json()["items"])

    assert search("ADA") == ["Ada"]
    assert search("analytical") == ["Ada"]
    assert search("0199") == ["Grace"]
    assert search("no-such-contact") == []


def test_lead_status_filter_returns_only_matching_contacts(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-contact-status")
    token = owner["access_token"]
    headers = Seed.headers(token)
    hot = _create_contact(client, token, first_name="Hot")
    _create_contact(client, token, first_name="Cold")
    client.put(f"/api/v1/contacts/{hot['id']}", json={"lead_status": "qualified"}, headers=headers)

    response = client.get("/api/v1/contacts", params={"lead_status": "qualified"}, headers=headers)

    assert [item["first_name"] for item in response.json()["items"]] == ["Hot"]


def test_filtered_total_counts_only_the_contacts_that_match(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-contact-total")
    token = owner["access_token"]
    headers = Seed.headers(token)
    hot = _create_contact(client, token, first_name="Hot")
    _create_contact(client, token, first_name="Cold")
    _create_contact(client, token, first_name="Warm")
    client.put(f"/api/v1/contacts/{hot['id']}", json={"lead_status": "qualified"}, headers=headers)

    body = client.get("/api/v1/contacts", params={"lead_status": "qualified"}, headers=headers).json()

    assert body["total"] == 1
    assert len(body["items"]) == 1


def test_get_contact_returns_404_for_unknown_and_foreign_ids_alike(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-contact-get")
    other = seed.owner("other-contact-get")
    own_id = seed.contact(owner["tenant_id"], "Ada")
    foreign_id = seed.contact(other["tenant_id"], "Outsider")
    headers = Seed.headers(owner["access_token"])

    own = client.get(f"/api/v1/contacts/{own_id}", headers=headers)
    unknown = client.get(f"/api/v1/contacts/{uuid4()}", headers=headers)
    foreign = client.get(f"/api/v1/contacts/{foreign_id}", headers=headers)

    assert own.status_code == 200
    assert own.json()["first_name"] == "Ada"
    assert unknown.status_code == foreign.status_code == 404
    assert unknown.json() == foreign.json() == {"detail": "Contact not found"}


def test_update_contact_changes_only_supplied_fields(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-contact-update")
    contact_id = seed.contact(owner["tenant_id"], "Ada")

    response = client.put(
        f"/api/v1/contacts/{contact_id}",
        json={"job_title": "Analyst", "lead_score": 72.5},
        headers=Seed.headers(owner["access_token"]),
    )

    body = response.json()
    assert response.status_code == 200
    assert body["job_title"] == "Analyst"
    assert body["lead_score"] == 72.5
    assert body["first_name"] == "Ada"


def test_update_unknown_contact_returns_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-contact-update-404")

    response = client.put(
        f"/api/v1/contacts/{uuid4()}",
        json={"job_title": "Analyst"},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Contact not found"}


def test_viewer_cannot_update_contacts(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-contact-viewer")
    contact_id = seed.contact(owner["tenant_id"])
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-contact-viewer"))

    response = client.put(
        f"/api/v1/contacts/{contact_id}",
        json={"job_title": "Hacked"},
        headers=Seed.headers(viewer),
    )

    assert response.status_code == 403


def test_manager_deletes_a_contact_and_it_disappears(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-contact-delete")
    contact_id = seed.contact(owner["tenant_id"])
    manager = seed.login(seed.member(owner["tenant_id"], "manager", "acme-contact-delete"))

    deleted = client.delete(f"/api/v1/contacts/{contact_id}", headers=Seed.headers(manager))
    after = client.get(f"/api/v1/contacts/{contact_id}", headers=Seed.headers(manager))

    assert deleted.status_code == 200
    assert deleted.json() == {"status": "deleted"}
    assert after.status_code == 404


def test_delete_unknown_contact_returns_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-contact-delete-404")

    response = client.delete(f"/api/v1/contacts/{uuid4()}", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 404
