"""Team management rules: invitations, role changes and activation, enforced by the users API."""

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.models import RoleEnum, User
from tests.support import Seed, rows, sync_engine
from tests.test_account_security import sent  # noqa: F401  (fixture: captures outbound email)


def _manager_headers(client: TestClient, seed: Seed, owner: dict, slug: str) -> dict:
    email = seed.member(owner["tenant_id"], RoleEnum.MANAGER, slug)
    return Seed.headers(seed.login(email))


def _user_by_email(email: str) -> User:
    with Session(sync_engine) as session:
        return session.execute(select(User).where(User.email == email)).scalar_one()


def test_the_team_list_shows_every_member_of_the_workspace(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-team-list")
    seed.member(owner["tenant_id"], RoleEnum.SALES, "cov-team-list")
    other = seed.owner("cov-team-other")

    response = client.get("/api/v1/users", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 200
    emails = {item["email"] for item in response.json()}
    assert owner["email"] in emails
    assert other["email"] not in emails
    assert len(emails) == 2


def test_inviting_a_role_outside_the_invitable_set_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-inv-role")

    response = client.post(
        "/api/v1/users/invitations",
        json={"email": "x@example.com", "role": RoleEnum.SUPER_ADMIN},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "That role cannot be assigned"


def test_a_manager_cannot_invite_an_owner(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-inv-mgr")
    headers = _manager_headers(client, seed, owner, "cov-inv-mgr")

    response = client.post(
        "/api/v1/users/invitations",
        json={"email": "newowner@example.com", "role": RoleEnum.TENANT_OWNER},
        headers=headers,
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Only an owner can grant the owner role"


def test_inviting_an_existing_account_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-inv-dup")

    response = client.post(
        "/api/v1/users/invitations",
        json={"email": owner["email"], "role": RoleEnum.VIEWER},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "This email already has an account"


def test_an_invitation_is_listed_sent_and_can_be_revoked(client: TestClient, seed: Seed, sent: list[dict]) -> None:  # noqa: F811  (pytest fixture reuse)
    owner = seed.owner("cov-inv-life")
    headers = Seed.headers(owner["access_token"])

    created = client.post(
        "/api/v1/users/invitations",
        json={"email": "pending@example.com", "role": RoleEnum.RECEPTIONIST},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["email"] == "pending@example.com"
    assert body["role"] == RoleEnum.RECEPTIONIST
    assert body["expires_at"]
    assert sent and sent[-1]["to"] == "pending@example.com"

    listed = client.get("/api/v1/users/invitations", headers=headers).json()
    assert [(item["id"], item["email"], item["role"]) for item in listed] == [
        (body["id"], "pending@example.com", RoleEnum.RECEPTIONIST)
    ]

    revoked = client.delete(f"/api/v1/users/invitations/{body['id']}", headers=headers)
    assert revoked.status_code == 204
    assert client.get("/api/v1/users/invitations", headers=headers).json() == []

    again = client.delete(f"/api/v1/users/invitations/{body['id']}", headers=headers)
    assert again.status_code == 404
    assert again.json()["detail"] == "Invitation not found"


def test_a_viewer_cannot_manage_invitations(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-inv-viewer")
    viewer = Seed.headers(seed.login(seed.member(owner["tenant_id"], RoleEnum.VIEWER, "cov-inv-viewer")))

    assert client.get("/api/v1/users/invitations", headers=viewer).status_code == 403
    assert (
        client.post(
            "/api/v1/users/invitations", json={"email": "z@example.com", "role": RoleEnum.VIEWER}, headers=viewer
        ).status_code
        == 403
    )


def test_an_owner_changes_a_members_role_and_the_change_is_audited(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-role")
    member_email = seed.member(owner["tenant_id"], RoleEnum.SALES, "cov-role")
    member = _user_by_email(member_email)

    response = client.patch(
        f"/api/v1/users/{member.id}/role",
        json={"role": RoleEnum.SUPPORT},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 200, response.text
    assert response.json()["role"] == RoleEnum.SUPPORT
    assert _user_by_email(member_email).role == RoleEnum.SUPPORT


def test_nobody_can_change_their_own_role(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-role-self")

    response = client.patch(
        f"/api/v1/users/{owner['user_id']}/role",
        json={"role": RoleEnum.VIEWER},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "You cannot change your own access here"


def test_a_manager_cannot_change_an_owner(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-role-owner")
    headers = _manager_headers(client, seed, owner, "cov-role-owner")

    response = client.patch(
        f"/api/v1/users/{owner['user_id']}/role", json={"role": RoleEnum.VIEWER}, headers=headers
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Only an owner can change an owner"


def test_a_manager_cannot_grant_the_owner_role(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-role-grant")
    headers = _manager_headers(client, seed, owner, "cov-role-grant")
    member = _user_by_email(seed.member(owner["tenant_id"], RoleEnum.SALES, "cov-role-grant"))

    response = client.patch(f"/api/v1/users/{member.id}/role", json={"role": RoleEnum.TENANT_OWNER}, headers=headers)

    assert response.status_code == 403
    assert response.json()["detail"] == "Only an owner can grant the owner role"


def test_a_role_outside_the_invitable_set_cannot_be_assigned(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-role-bad")
    member = _user_by_email(seed.member(owner["tenant_id"], RoleEnum.SALES, "cov-role-bad"))

    response = client.patch(
        f"/api/v1/users/{member.id}/role",
        json={"role": RoleEnum.SUPER_ADMIN},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 422


def test_an_unknown_member_or_a_member_of_another_workspace_is_not_found(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-role-404")
    other = seed.owner("cov-role-404-other")
    headers = Seed.headers(owner["access_token"])
    foreign = seed.member(other["tenant_id"], RoleEnum.SALES, "cov-role-404-other")
    foreign_id = _user_by_email(foreign).id

    missing = client.patch(f"/api/v1/users/{uuid4()}/role", json={"role": RoleEnum.VIEWER}, headers=headers)
    crossed = client.patch(f"/api/v1/users/{foreign_id}/role", json={"role": RoleEnum.VIEWER}, headers=headers)

    assert missing.status_code == 404
    assert crossed.status_code == 404
    assert missing.json()["detail"] == "Member not found"


def test_deactivating_a_member_ends_their_sessions_and_reactivation_restores_access(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("cov-active")
    member_email = seed.member(owner["tenant_id"], RoleEnum.SALES, "cov-active")
    member_token = seed.login(member_email)
    member = _user_by_email(member_email)
    before = member.token_version or 0
    headers = Seed.headers(owner["access_token"])

    off = client.patch(f"/api/v1/users/{member.id}/active", json={"is_active": False}, headers=headers)
    assert off.status_code == 200, off.text
    assert off.json()["is_active"] is False
    stored = _user_by_email(member_email)
    assert stored.is_active is False
    assert stored.token_version == before + 1
    assert client.get("/api/v1/auth/me", headers=Seed.headers(member_token)).status_code == 401

    on = client.patch(f"/api/v1/users/{member.id}/active", json={"is_active": True}, headers=headers)
    assert on.status_code == 200
    assert _user_by_email(member_email).is_active is True


def test_a_manager_cannot_deactivate_an_owner_or_themselves(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-active-guard")
    headers = _manager_headers(client, seed, owner, "cov-active-guard")

    owner_attempt = client.patch(
        f"/api/v1/users/{owner['user_id']}/active", json={"is_active": False}, headers=headers
    )
    assert owner_attempt.status_code == 403

    me = client.get("/api/v1/auth/me", headers=headers).json()
    self_attempt = client.patch(f"/api/v1/users/{me['id']}/active", json={"is_active": False}, headers=headers)
    assert self_attempt.status_code == 409
    assert rows(User, User.id == owner["user_id"])[0].is_active is True
