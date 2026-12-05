"""Role-based access control on every write path, billing and tenant status."""

from fastapi.testclient import TestClient

from app.models.models import RoleEnum
from tests.support import Seed


def _create_contact(client: TestClient, token: str) -> dict:
    response = client.post(
        "/api/v1/contacts",
        json={"first_name": "Ada", "email": "ada@example.com"},
        headers=Seed.headers(token),
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_viewer_can_read_contacts(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme")
    _create_contact(client, owner["access_token"])
    viewer = seed.login(seed.member(owner["tenant_id"], RoleEnum.VIEWER, "acme"))

    response = client.get("/api/v1/contacts", headers=Seed.headers(viewer))

    assert response.status_code == 200
    assert response.json()["total"] == 1


def test_viewer_cannot_create_contact(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme")
    viewer = seed.login(seed.member(owner["tenant_id"], RoleEnum.VIEWER, "acme"))

    response = client.post(
        "/api/v1/contacts",
        json={"first_name": "Blocked"},
        headers=Seed.headers(viewer),
    )

    assert response.status_code == 403


def test_receptionist_can_create_contact(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme")
    receptionist = seed.login(seed.member(owner["tenant_id"], RoleEnum.RECEPTIONIST, "acme"))

    response = client.post(
        "/api/v1/contacts",
        json={"first_name": "Allowed"},
        headers=Seed.headers(receptionist),
    )

    assert response.status_code == 200


def test_receptionist_cannot_delete_contact(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme")
    contact = _create_contact(client, owner["access_token"])
    receptionist = seed.login(seed.member(owner["tenant_id"], RoleEnum.RECEPTIONIST, "acme"))

    response = client.delete(f"/api/v1/contacts/{contact['id']}", headers=Seed.headers(receptionist))

    assert response.status_code == 403
    still_there = client.get(f"/api/v1/contacts/{contact['id']}", headers=Seed.headers(owner["access_token"]))
    assert still_there.status_code == 200


def test_manager_can_delete_contact(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme")
    contact = _create_contact(client, owner["access_token"])
    manager = seed.login(seed.member(owner["tenant_id"], RoleEnum.MANAGER, "acme"))

    response = client.delete(f"/api/v1/contacts/{contact['id']}", headers=Seed.headers(manager))

    assert response.status_code == 200


def test_receptionist_cannot_upgrade_plan(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme")
    receptionist = seed.login(seed.member(owner["tenant_id"], RoleEnum.RECEPTIONIST, "acme"))

    response = client.post(
        "/api/v1/billing/upgrade",
        params={"new_plan": "business"},
        headers=Seed.headers(receptionist),
    )

    assert response.status_code == 403


def test_owner_passes_the_role_check_for_plan_changes(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme")

    response = client.post(
        "/api/v1/billing/upgrade",
        params={"new_plan": "business"},
        headers=Seed.headers(owner["access_token"]),
    )

    # The owner is authorised; without a Stripe subscription the change is refused until checkout is done.
    assert response.status_code == 409


def test_manager_cannot_upgrade_plan(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme")
    manager = seed.login(seed.member(owner["tenant_id"], RoleEnum.MANAGER, "acme"))

    response = client.post(
        "/api/v1/billing/upgrade",
        params={"new_plan": "business"},
        headers=Seed.headers(manager),
    )

    assert response.status_code == 403


def test_receptionist_cannot_cancel_subscription(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme")
    receptionist = seed.login(seed.member(owner["tenant_id"], RoleEnum.RECEPTIONIST, "acme"))

    response = client.post("/api/v1/billing/cancel", headers=Seed.headers(receptionist))

    assert response.status_code == 403


def test_receptionist_cannot_read_billing(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme")
    receptionist = seed.login(seed.member(owner["tenant_id"], RoleEnum.RECEPTIONIST, "acme"))

    response = client.get("/api/v1/billing/subscription", headers=Seed.headers(receptionist))

    assert response.status_code == 403


def test_cross_tenant_contact_is_not_visible(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme")
    contact = _create_contact(client, acme["access_token"])
    globex = seed.owner("globex")

    response = client.get(f"/api/v1/contacts/{contact['id']}", headers=Seed.headers(globex["access_token"]))

    assert response.status_code == 404


def test_inactive_tenant_user_is_rejected(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme")
    seed.set_tenant_active(owner["tenant_id"], False)

    response = client.get("/api/v1/auth/me", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 401
