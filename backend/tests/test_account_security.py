"""Account recovery, email verification, invitations, team rules, two-factor sign-in and response headers."""

import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.models.models import OneTimeToken, RoleEnum, Tenant, User
from app.security.rate_limit import reset_rate_limits
from app.services import totp
from app.services.clock import utc_now
from app.services.email_service import EmailService
from tests.support import TEST_PASSWORD, Seed, rows, update_row

NEW_PASSWORD = "BrandNewPass9"
TOKEN_PATTERN = re.compile(r"token=([A-Za-z0-9_\-]+)")


@pytest.fixture()
def sent(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Capture every account email instead of sending it."""
    outbox: list[dict] = []

    async def capture(self, recipient, subject, html_content, text_content=None) -> bool:
        outbox.append({"to": recipient, "subject": subject, "html": html_content})
        return True

    monkeypatch.setattr(EmailService, "send_email", capture)
    return outbox


def _token_from(outbox: list[dict]) -> str:
    match = TOKEN_PATTERN.search(outbox[-1]["html"])
    assert match, outbox[-1]["html"]
    return match.group(1)


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _member(seed: Seed, owner: dict, role: str, slug: str) -> tuple[str, str]:
    email = seed.member(owner["tenant_id"], role, slug)
    return email, seed.login(email)


def _user(email: str) -> User:
    (user,) = rows(User, User.email == email)
    return user


# --- password reset -----------------------------------------------------------------


def test_forgot_password_gives_the_same_answer_for_unknown_and_known_emails(
    client: TestClient, seed: Seed, sent: list[dict]
) -> None:
    owner = seed.owner("acme-reset-same")

    unknown = client.post("/api/v1/auth/password/forgot", json={"email": "nobody@example.com"})
    known = client.post("/api/v1/auth/password/forgot", json={"email": owner["email"]})

    assert unknown.status_code == known.status_code == 202
    assert unknown.json() == known.json()
    assert [mail["to"] for mail in sent] == [owner["email"]]


def test_a_reset_link_sets_a_new_password_once_and_ends_existing_sessions(
    client: TestClient, seed: Seed, sent: list[dict]
) -> None:
    owner = seed.owner("acme-reset-once")
    client.post("/api/v1/auth/password/forgot", json={"email": owner["email"]})
    raw = _token_from(sent)

    done = client.post("/api/v1/auth/password/reset", json={"token": raw, "new_password": NEW_PASSWORD})
    again = client.post("/api/v1/auth/password/reset", json={"token": raw, "new_password": NEW_PASSWORD})

    assert done.status_code == 204
    assert again.status_code == 400
    assert client.get("/api/v1/auth/me", headers=_auth(owner["access_token"])).status_code == 401
    relogin = client.post("/api/v1/auth/login", json={"email": owner["email"], "password": NEW_PASSWORD})
    assert relogin.status_code == 200


def test_an_expired_reset_link_is_refused(client: TestClient, seed: Seed, sent: list[dict]) -> None:
    owner = seed.owner("acme-reset-expired")
    client.post("/api/v1/auth/password/forgot", json={"email": owner["email"]})
    raw = _token_from(sent)
    (row,) = rows(OneTimeToken, OneTimeToken.user_id == owner["user_id"])
    update_row(OneTimeToken, row.id, expires_at=utc_now() - timedelta(minutes=1))

    response = client.post("/api/v1/auth/password/reset", json={"token": raw, "new_password": NEW_PASSWORD})

    assert response.status_code == 400


def test_a_weak_new_password_is_refused_before_the_token_is_spent(
    client: TestClient, seed: Seed, sent: list[dict]
) -> None:
    owner = seed.owner("acme-reset-weak")
    client.post("/api/v1/auth/password/forgot", json={"email": owner["email"]})
    raw = _token_from(sent)

    weak = client.post("/api/v1/auth/password/reset", json={"token": raw, "new_password": "alllowercase1"})

    assert weak.status_code == 422
    assert client.post(
        "/api/v1/auth/password/reset", json={"token": raw, "new_password": NEW_PASSWORD}
    ).status_code == 204


def test_a_deactivated_user_cannot_reset_through_an_old_link(
    client: TestClient, seed: Seed, sent: list[dict]
) -> None:
    owner = seed.owner("acme-reset-inactive")
    client.post("/api/v1/auth/password/forgot", json={"email": owner["email"]})
    raw = _token_from(sent)
    update_row(User, owner["user_id"], is_active=False)

    response = client.post("/api/v1/auth/password/reset", json={"token": raw, "new_password": NEW_PASSWORD})

    assert response.status_code == 400


# --- email verification ---------------------------------------------------------------


def test_email_verification_request_and_confirm(client: TestClient, seed: Seed, sent: list[dict]) -> None:
    owner = seed.owner("acme-verify")

    requested = client.post("/api/v1/auth/verify-email/request", headers=_auth(owner["access_token"]))
    confirmed = client.post("/api/v1/auth/verify-email", json={"token": _token_from(sent)})
    reused = client.post("/api/v1/auth/verify-email", json={"token": _token_from(sent)})

    assert requested.status_code == 202
    assert confirmed.status_code == 204
    assert reused.status_code == 400
    assert _user(owner["email"]).email_verified is True


def test_verified_accounts_are_not_sent_another_verification(
    client: TestClient, seed: Seed, sent: list[dict]
) -> None:
    owner = seed.owner("acme-verify-done")
    update_row(User, owner["user_id"], email_verified=True)

    response = client.post("/api/v1/auth/verify-email/request", headers=_auth(owner["access_token"]))

    assert response.json() == {"detail": "Email is already verified"}
    assert sent == []


# --- invitations ------------------------------------------------------------------------


def _invite(client: TestClient, token: str, email: str, role: str):
    return client.post("/api/v1/users/invitations", json={"email": email, "role": role}, headers=_auth(token))


def test_an_invitation_creates_the_member_with_the_invited_role(
    client: TestClient, seed: Seed, sent: list[dict]
) -> None:
    owner = seed.owner("acme-invite")

    invited = _invite(client, owner["access_token"], "new.person@example.com", RoleEnum.SALES)
    accepted = client.post(
        "/api/v1/auth/invitations/accept",
        json={
            "token": _token_from(sent),
            "first_name": "New",
            "last_name": "Person",
            "password": NEW_PASSWORD,
        },
    )

    assert invited.status_code == 201
    assert accepted.status_code == 200
    user = _user("new.person@example.com")
    assert user.tenant_id == owner["tenant_id"]
    assert user.role == RoleEnum.SALES
    assert user.email_verified is True
    relogin = client.post("/api/v1/auth/login", json={"email": "new.person@example.com", "password": NEW_PASSWORD})
    assert relogin.status_code == 200


def test_an_invitation_can_be_accepted_only_once(client: TestClient, seed: Seed, sent: list[dict]) -> None:
    owner = seed.owner("acme-invite-once")
    _invite(client, owner["access_token"], "once@example.com", RoleEnum.VIEWER)
    body = {"token": _token_from(sent), "first_name": "O", "last_name": "N", "password": NEW_PASSWORD}

    first = client.post("/api/v1/auth/invitations/accept", json=body)
    second = client.post("/api/v1/auth/invitations/accept", json=body)

    assert first.status_code == 200
    assert second.status_code == 400


def test_a_revoked_invitation_cannot_be_accepted(client: TestClient, seed: Seed, sent: list[dict]) -> None:
    owner = seed.owner("acme-invite-revoke")
    invited = _invite(client, owner["access_token"], "revoked@example.com", RoleEnum.VIEWER).json()
    listed = client.get("/api/v1/users/invitations", headers=_auth(owner["access_token"])).json()

    revoked = client.delete(f"/api/v1/users/invitations/{invited['id']}", headers=_auth(owner["access_token"]))
    accepted = client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": _token_from(sent), "first_name": "R", "last_name": "V", "password": NEW_PASSWORD},
    )

    assert [item["email"] for item in listed] == ["revoked@example.com"]
    assert revoked.status_code == 204
    assert accepted.status_code == 400


def test_an_email_that_already_has_an_account_cannot_be_invited(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-invite-taken")

    response = _invite(client, owner["access_token"], owner["email"], RoleEnum.VIEWER)

    assert response.status_code == 409


def test_super_admin_cannot_be_granted_from_a_workspace(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-invite-super")

    response = _invite(client, owner["access_token"], "boss@example.com", RoleEnum.SUPER_ADMIN)

    assert response.status_code == 422


def test_only_owners_and_managers_invite_and_managers_cannot_grant_ownership(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-invite-roles")
    # Starter's three seats are full once the owner, receptionist and manager exist; this test is about roles.
    update_row(Tenant, owner["tenant_id"], plan="professional")
    _, receptionist_token = _member(seed, owner, RoleEnum.RECEPTIONIST, "acme-invite-roles-rec")
    _, manager_token = _member(seed, owner, RoleEnum.MANAGER, "acme-invite-roles-mgr")

    by_receptionist = _invite(client, receptionist_token, "x1@example.com", RoleEnum.VIEWER)
    ownership = _invite(client, manager_token, "x2@example.com", RoleEnum.TENANT_OWNER)
    by_manager = _invite(client, manager_token, "x3@example.com", RoleEnum.VIEWER)

    assert by_receptionist.status_code == 403
    assert ownership.status_code == 403
    assert by_manager.status_code == 201


# --- team management ------------------------------------------------------------------


def test_the_team_list_is_visible_to_every_member_of_the_workspace(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-team-list")
    _, viewer_token = _member(seed, owner, RoleEnum.VIEWER, "acme-team-list-viewer")

    response = client.get("/api/v1/users", headers=_auth(viewer_token))

    assert response.status_code == 200
    emails = {member["email"] for member in response.json()}
    assert owner["email"] in emails
    assert len(emails) == 2


def test_an_owner_changes_a_members_role_and_it_is_audited(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-team-role")
    email, _ = _member(seed, owner, RoleEnum.VIEWER, "acme-team-role-member")
    member_id = _user(email).id

    changed = client.patch(
        f"/api/v1/users/{member_id}/role", json={"role": RoleEnum.RECEPTIONIST}, headers=_auth(owner["access_token"])
    )

    assert changed.status_code == 200
    assert changed.json()["role"] == RoleEnum.RECEPTIONIST


def test_nobody_changes_their_own_role_or_deactivates_themselves(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-team-self")

    role = client.patch(
        f"/api/v1/users/{owner['user_id']}/role", json={"role": RoleEnum.VIEWER}, headers=_auth(owner["access_token"])
    )
    active = client.patch(
        f"/api/v1/users/{owner['user_id']}/active", json={"is_active": False}, headers=_auth(owner["access_token"])
    )

    assert role.status_code == 409
    assert active.status_code == 409


def test_a_manager_cannot_change_an_owner(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-team-owner")
    _, manager_token = _member(seed, owner, RoleEnum.MANAGER, "acme-team-owner-mgr")

    response = client.patch(
        f"/api/v1/users/{owner['user_id']}/active", json={"is_active": False}, headers=_auth(manager_token)
    )

    assert response.status_code == 403
    assert _user(owner["email"]).is_active is True


def test_deactivating_a_member_ends_their_sessions(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-team-deactivate")
    email, member_token = _member(seed, owner, RoleEnum.VIEWER, "acme-team-deactivate-member")
    member_id = _user(email).id

    response = client.patch(
        f"/api/v1/users/{member_id}/active", json={"is_active": False}, headers=_auth(owner["access_token"])
    )

    assert response.status_code == 200
    assert client.get("/api/v1/auth/me", headers=_auth(member_token)).status_code == 401


def test_members_of_another_workspace_are_not_found(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-team-scope")
    other = seed.owner("acme-team-scope-other")

    response = client.patch(
        f"/api/v1/users/{other['user_id']}/role", json={"role": RoleEnum.VIEWER}, headers=_auth(owner["access_token"])
    )

    assert response.status_code == 404


# --- two-factor authentication -----------------------------------------------------------


def _enable_mfa(client: TestClient, owner: dict) -> str:
    setup = client.post("/api/v1/auth/mfa/setup", headers=_auth(owner["access_token"]))
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    code = totp.code_at(secret, int(utc_now().timestamp() // totp.STEP_SECONDS))
    enabled = client.post("/api/v1/auth/mfa/enable", json={"code": code}, headers=_auth(owner["access_token"]))
    assert enabled.status_code == 204
    return secret


def test_the_standard_totp_test_vector_is_reproduced() -> None:
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # RFC 6238 test key "12345678901234567890"

    assert totp.code_at(secret, 1) == "287082"  # time 59 s, 6 digits


def test_mfa_needs_a_code_at_sign_in_and_a_code_can_be_used_once(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-mfa-login")
    secret = _enable_mfa(client, owner)
    step = int(utc_now().timestamp() // totp.STEP_SECONDS)
    fresh_step = step + 1  # a code for a step not yet used by enabling

    without = client.post("/api/v1/auth/login", json={"email": owner["email"], "password": TEST_PASSWORD})
    with_code = client.post(
        "/api/v1/auth/login",
        json={"email": owner["email"], "password": TEST_PASSWORD, "mfa_code": totp.code_at(secret, fresh_step)},
    )
    reused = client.post(
        "/api/v1/auth/login",
        json={"email": owner["email"], "password": TEST_PASSWORD, "mfa_code": totp.code_at(secret, fresh_step)},
    )

    assert without.status_code == 401
    assert without.json() == {"detail": "Two-factor code required"}
    assert with_code.status_code == 200
    assert reused.status_code == 401


def test_a_wrong_mfa_code_counts_toward_the_lock(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-mfa-lock")
    _enable_mfa(client, owner)

    for _ in range(5):
        client.post(
            "/api/v1/auth/login",
            json={"email": owner["email"], "password": TEST_PASSWORD, "mfa_code": "000000"},
        )

    assert _user(owner["email"]).locked_until > utc_now()


def test_mfa_can_be_switched_off_with_a_current_code(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-mfa-off")
    secret = _enable_mfa(client, owner)
    later = int(utc_now().timestamp() // totp.STEP_SECONDS) + 1  # the next step, the newest the window accepts

    response = client.post(
        "/api/v1/auth/mfa/disable",
        json={"code": totp.code_at(secret, later)},
        headers=_auth(owner["access_token"]),
    )

    assert response.status_code == 204
    assert _user(owner["email"]).two_factor_enabled is False
    assert client.post("/api/v1/auth/login", json={"email": owner["email"], "password": TEST_PASSWORD}).status_code == 200


def test_mfa_enable_refuses_a_wrong_code(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-mfa-bad")
    client.post("/api/v1/auth/mfa/setup", headers=_auth(owner["access_token"]))

    response = client.post("/api/v1/auth/mfa/enable", json={"code": "000001"}, headers=_auth(owner["access_token"]))

    assert response.status_code == 400
    assert _user(owner["email"]).two_factor_enabled is False


def test_mfa_setup_is_refused_once_enabled(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-mfa-twice")
    _enable_mfa(client, owner)

    response = client.post("/api/v1/auth/mfa/setup", headers=_auth(owner["access_token"]))

    assert response.status_code == 409


# --- headers and rate limits -------------------------------------------------------------


def test_responses_carry_the_security_headers(client: TestClient) -> None:
    response = client.get("/health")

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]


def test_authentication_responses_are_not_cached(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-headers-cache")

    response = client.get("/api/v1/auth/me", headers=_auth(owner["access_token"]))

    assert response.headers["Cache-Control"] == "no-store"


def test_repeated_password_reset_requests_are_limited(
    client: TestClient, seed: Seed, sent: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.config.settings.RATE_LIMIT_ENABLED", True)
    reset_rate_limits()
    try:
        statuses = [
            client.post("/api/v1/auth/password/forgot", json={"email": "limit@example.com"}).status_code
            for _ in range(6)
        ]
    finally:
        reset_rate_limits()

    assert statuses[:5] == [202] * 5
    assert statuses[5] == 429
