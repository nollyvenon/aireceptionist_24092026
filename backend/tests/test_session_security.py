"""Sessions end on logout, and repeated failed logins lock the account for a while."""

from datetime import timedelta

import jwt
from fastapi.testclient import TestClient

from app.config import settings
from app.models.models import User
from app.services.clock import utc_now
from tests.support import TEST_PASSWORD, Seed, rows, update_row

GENERIC_401 = {"detail": "Invalid email or password"}


def _logout(client: TestClient, token: str):
    return client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})


def _me(client: TestClient, token: str):
    return client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})


def _user(email: str) -> User:
    (user,) = rows(User, User.email == email)
    return user


def test_logout_ends_the_session_for_the_access_token(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-logout-access")
    assert _me(client, owner["access_token"]).status_code == 200

    assert _logout(client, owner["access_token"]).status_code == 204

    assert _me(client, owner["access_token"]).status_code == 401


def test_logout_also_ends_the_refresh_token(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-logout-refresh")

    _logout(client, owner["access_token"])

    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": owner["refresh_token"]})
    assert refreshed.status_code == 401


def test_logout_needs_a_valid_access_token(client: TestClient) -> None:
    assert client.post("/api/v1/auth/logout").status_code == 401
    assert _logout(client, "not-a-token").status_code == 401


def test_logout_ends_every_session_of_that_user_but_no_one_else(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-logout-scope")
    first_device = seed.login(owner["email"])
    second_device = seed.login(owner["email"])
    colleague = seed.owner("acme-logout-colleague")

    _logout(client, first_device)

    assert _me(client, second_device).status_code == 401
    assert _me(client, colleague["access_token"]).status_code == 200


def test_logging_in_again_after_logout_gives_a_working_session(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-logout-again")
    _logout(client, owner["access_token"])

    fresh = seed.login(owner["email"])

    assert _me(client, fresh).status_code == 200


def test_logout_is_recorded_in_the_audit_trail(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-logout-audit")

    _logout(client, owner["access_token"])

    from app.models.models import AuditLog

    assert len(rows(AuditLog, AuditLog.action == "auth.logout")) == 1


def test_a_token_issued_before_versioning_still_works_until_logout(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-legacy-token")
    legacy = jwt.encode(
        {"sub": str(owner["user_id"]), "type": "access", "exp": utc_now() + timedelta(minutes=5)},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    assert _me(client, legacy).status_code == 200

    _logout(client, owner["access_token"])

    assert _me(client, legacy).status_code == 401


def test_five_wrong_passwords_lock_the_account_and_the_correct_one_is_refused(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-lock")

    for _ in range(5):
        client.post("/api/v1/auth/login", json={"email": owner["email"], "password": "WrongPassword123"})

    locked = client.post("/api/v1/auth/login", json={"email": owner["email"], "password": TEST_PASSWORD})

    assert locked.status_code == 401
    assert locked.json() == GENERIC_401
    assert _user(owner["email"]).locked_until > utc_now()


def test_the_lock_is_the_same_response_as_a_wrong_password(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lock-same")
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"email": owner["email"], "password": "WrongPassword123"})

    locked = client.post("/api/v1/auth/login", json={"email": owner["email"], "password": "WrongPassword123"})

    assert locked.status_code == 401
    assert locked.json() == GENERIC_401


def test_the_account_opens_again_after_the_lock_expires(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lock-expiry")
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"email": owner["email"], "password": "WrongPassword123"})
    update_row(User, _user(owner["email"]).id, locked_until=utc_now() - timedelta(seconds=1))

    response = client.post("/api/v1/auth/login", json={"email": owner["email"], "password": TEST_PASSWORD})

    assert response.status_code == 200
    user = _user(owner["email"])
    assert user.login_attempts == 0
    assert user.locked_until is None


def test_a_successful_login_clears_earlier_failures(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lock-reset")
    for _ in range(3):
        client.post("/api/v1/auth/login", json={"email": owner["email"], "password": "WrongPassword123"})

    client.post("/api/v1/auth/login", json={"email": owner["email"], "password": TEST_PASSWORD})

    assert _user(owner["email"]).login_attempts == 0


def test_unknown_accounts_do_not_get_locked(client: TestClient) -> None:
    for _ in range(6):
        response = client.post("/api/v1/auth/login", json={"email": "ghost@example.com", "password": "x" * 10})
        assert response.status_code == 401
