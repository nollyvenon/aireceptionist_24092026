from uuid import uuid4

from fastapi.testclient import TestClient

from tests.support import Seed


def test_owner_registers_a_phone_number_routed_to_an_agent(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-phone-create")
    agent_id = seed.agent(owner["tenant_id"])

    response = client.post(
        "/api/v1/phone-numbers",
        json={
            "number": "+15550100",
            "country": "US",
            "ai_agent_id": str(agent_id),
            "forwarding_number": "+15550123",
        },
        headers=Seed.headers(owner["access_token"]),
    )

    body = response.json()
    assert response.status_code == 200
    assert body["number"] == "+15550100"
    assert body["ai_agent_id"] == str(agent_id)
    assert body["provider"] == "twilio"


def test_phone_number_can_be_registered_without_an_agent(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-phone-no-agent")

    response = client.post(
        "/api/v1/phone-numbers",
        json={"number": "+15550101"},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 200
    assert response.json()["ai_agent_id"] is None


def test_receptionist_cannot_register_phone_numbers(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-phone-role")
    receptionist = seed.login(seed.member(owner["tenant_id"], "receptionist", "acme-phone-role"))

    response = client.post(
        "/api/v1/phone-numbers",
        json={"number": "+15550102"},
        headers=Seed.headers(receptionist),
    )

    assert response.status_code == 403


def test_list_phone_numbers_excludes_other_workspaces(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-phone-list")
    seed.phone_number(owner["tenant_id"], "+15550110")
    seed.phone_number(seed.tenant("other-phone-list"), "+15550999")

    body = client.get("/api/v1/phone-numbers", headers=Seed.headers(owner["access_token"])).json()

    assert [item["number"] for item in body["items"]] == ["+15550110"]


def test_get_phone_number_returns_404_for_unknown_and_foreign_ids_alike(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-phone-get")
    other = seed.owner("other-phone-get")
    own_id = seed.phone_number(owner["tenant_id"], "+15550120")
    foreign_id = seed.phone_number(other["tenant_id"], "+15550998")
    headers = Seed.headers(owner["access_token"])

    own = client.get(f"/api/v1/phone-numbers/{own_id}", headers=headers)
    unknown = client.get(f"/api/v1/phone-numbers/{uuid4()}", headers=headers)
    foreign = client.get(f"/api/v1/phone-numbers/{foreign_id}", headers=headers)

    assert own.status_code == 200
    assert own.json()["number"] == "+15550120"
    assert unknown.status_code == foreign.status_code == 404
    assert unknown.json() == foreign.json() == {"detail": "Phone number not found"}


def test_manager_deletes_a_phone_number(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-phone-delete")
    phone_id = seed.phone_number(owner["tenant_id"], "+15550130")
    manager = seed.login(seed.member(owner["tenant_id"], "manager", "acme-phone-delete"))

    deleted = client.delete(f"/api/v1/phone-numbers/{phone_id}", headers=Seed.headers(manager))
    gone = client.get(f"/api/v1/phone-numbers/{phone_id}", headers=Seed.headers(manager))

    assert deleted.json() == {"status": "deleted"}
    assert gone.status_code == 404


def test_receptionist_cannot_delete_phone_numbers(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-phone-delete-role")
    phone_id = seed.phone_number(owner["tenant_id"], "+15550140")
    receptionist = seed.login(seed.member(owner["tenant_id"], "receptionist", "acme-phone-delete-role"))

    response = client.delete(f"/api/v1/phone-numbers/{phone_id}", headers=Seed.headers(receptionist))

    assert response.status_code == 403


def test_delete_unknown_phone_number_returns_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-phone-delete-404")

    response = client.delete(f"/api/v1/phone-numbers/{uuid4()}", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 404
    assert response.json() == {"detail": "Phone number not found"}
