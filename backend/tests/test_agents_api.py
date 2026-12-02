from uuid import uuid4

from fastapi.testclient import TestClient

from tests.support import Seed


def test_list_agents_returns_only_this_workspace(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-agent-list")
    seed.agent(owner["tenant_id"], "Front Desk")
    seed.agent(owner["tenant_id"], "After Hours")
    seed.agent(seed.tenant("other-agent-list"), "Outsider")

    body = client.get("/api/v1/agents", headers=Seed.headers(owner["access_token"])).json()

    assert body["total"] == 2
    assert sorted(item["name"] for item in body["items"]) == ["After Hours", "Front Desk"]


def test_owner_creates_an_agent_with_default_settings(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-agent-create")

    response = client.post(
        "/api/v1/agents",
        json={"name": "Night Desk", "greeting": "Hello, how can I help?"},
        headers=Seed.headers(owner["access_token"]),
    )

    body = response.json()
    assert response.status_code == 200
    assert body["name"] == "Night Desk"
    assert body["temperature"] == 0.7
    assert body["max_tokens"] == 2000
    assert body["is_active"] is True
    assert body["is_trained"] is False


def test_receptionist_cannot_create_agents(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-agent-create-role")
    receptionist = seed.login(seed.member(owner["tenant_id"], "receptionist", "acme-agent-create-role"))

    response = client.post("/api/v1/agents", json={"name": "Blocked"}, headers=Seed.headers(receptionist))

    assert response.status_code == 403


def test_get_agent_returns_404_for_unknown_and_foreign_ids_alike(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-agent-get")
    other = seed.owner("other-agent-get")
    own_id = seed.agent(owner["tenant_id"], "Front Desk")
    foreign_id = seed.agent(other["tenant_id"], "Outsider")
    headers = Seed.headers(owner["access_token"])

    own = client.get(f"/api/v1/agents/{own_id}", headers=headers)
    unknown = client.get(f"/api/v1/agents/{uuid4()}", headers=headers)
    foreign = client.get(f"/api/v1/agents/{foreign_id}", headers=headers)

    assert own.status_code == 200
    assert own.json()["name"] == "Front Desk"
    assert unknown.status_code == foreign.status_code == 404
    assert unknown.json() == foreign.json() == {"detail": "Agent not found"}


def test_manager_updates_agent_behaviour(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-agent-update")
    agent_id = seed.agent(owner["tenant_id"])
    manager = seed.login(seed.member(owner["tenant_id"], "manager", "acme-agent-update"))

    response = client.put(
        f"/api/v1/agents/{agent_id}",
        json={"temperature": 0.2, "max_tokens": 500, "can_book_appointments": False},
        headers=Seed.headers(manager),
    )

    body = response.json()
    assert response.status_code == 200
    assert body["temperature"] == 0.2
    assert body["max_tokens"] == 500
    assert body["name"] == "Front Desk"


def test_update_unknown_agent_returns_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-agent-update-404")

    response = client.put(
        f"/api/v1/agents/{uuid4()}",
        json={"temperature": 0.2},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Agent not found"}


def test_receptionist_cannot_update_agents(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-agent-update-role")
    agent_id = seed.agent(owner["tenant_id"])
    receptionist = seed.login(seed.member(owner["tenant_id"], "receptionist", "acme-agent-update-role"))

    response = client.put(
        f"/api/v1/agents/{agent_id}",
        json={"temperature": 0.9},
        headers=Seed.headers(receptionist),
    )

    assert response.status_code == 403
