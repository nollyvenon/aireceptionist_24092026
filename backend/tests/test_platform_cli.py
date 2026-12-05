"""The operator CLI grants and revokes platform admin access. Each change writes a platform audit row with no actor."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.cli import main
from app.models.models import PlatformAuditLog, RoleEnum, Tenant, User
from app.security.security import hash_password
from tests.platform_support import make_platform_admin
from tests.support import TEST_PASSWORD, Seed, rows, sync_engine


def test_grant_makes_an_existing_user_a_platform_admin_and_audits_it(
    seed: Seed, capsys: pytest.CaptureFixture[str]
) -> None:
    owner = seed.owner("acme-dental")

    exit_code = main(["grant-platform-admin", "--email", owner["email"]])

    assert exit_code == 0
    out = capsys.readouterr().out
    assert f"Granted platform admin to {owner['email']}." in out
    assert "two-factor authentication is off" in out
    assert rows(User, User.email == owner["email"])[0].role == RoleEnum.SUPER_ADMIN
    audit = rows(PlatformAuditLog, PlatformAuditLog.action == "platform_admin.granted")
    assert len(audit) == 1
    assert audit[0].actor_user_id is None
    assert audit[0].tenant_id == owner["tenant_id"]
    assert audit[0].changes == {"role": {"from": RoleEnum.TENANT_OWNER, "to": RoleEnum.SUPER_ADMIN}}


def test_granting_an_existing_admin_again_changes_nothing(seed: Seed, capsys: pytest.CaptureFixture[str]) -> None:
    owner = seed.owner("acme-dental")
    main(["grant-platform-admin", "--email", owner["email"]])
    capsys.readouterr()

    exit_code = main(["grant-platform-admin", "--email", owner["email"]])

    assert exit_code == 0
    assert "already a platform admin. Nothing changed." in capsys.readouterr().out
    assert len(rows(PlatformAuditLog, PlatformAuditLog.action == "platform_admin.granted")) == 1


def test_granting_an_unknown_email_fails_with_exit_code_one(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main(["grant-platform-admin", "--email", "nobody@example.com"])

    assert exit_code == 1
    assert "No user has the email nobody@example.com" in capsys.readouterr().err


def test_an_email_held_by_two_users_is_refused_rather_than_guessed(
    seed: Seed, capsys: pytest.CaptureFixture[str]
) -> None:
    owner = seed.owner("acme-dental")
    beta_tenant = seed.tenant("beta-co")
    with Session(sync_engine) as session:
        session.add(
            User(
                tenant_id=beta_tenant,
                email=owner["email"],
                password_hash=hash_password(TEST_PASSWORD),
                role=RoleEnum.TENANT_OWNER,
                is_active=True,
            )
        )
        session.commit()

    exit_code = main(["grant-platform-admin", "--email", owner["email"]])

    assert exit_code == 1
    assert "More than one user has the email" in capsys.readouterr().err
    assert rows(User, User.email == owner["email"], User.role == RoleEnum.SUPER_ADMIN) == []


def test_revoking_access_moves_the_admin_to_a_tenant_role_and_ends_their_sessions(
    client: TestClient, seed: Seed, capsys: pytest.CaptureFixture[str]
) -> None:
    admin = make_platform_admin(seed)
    assert client.get("/api/v1/platform/tenants", headers=admin.headers).status_code == 200

    exit_code = main(["revoke-platform-admin", "--email", admin.email, "--role", RoleEnum.MANAGER])

    assert exit_code == 0
    assert f"Revoked platform admin from {admin.email}. Their role is now manager" in capsys.readouterr().out
    stored = rows(User, User.id == admin.user_id)[0]
    assert stored.role == RoleEnum.MANAGER
    assert stored.token_version == 1
    assert client.get("/api/v1/platform/tenants", headers=admin.headers).status_code == 401
    audit = rows(PlatformAuditLog, PlatformAuditLog.action == "platform_admin.revoked")
    assert len(audit) == 1
    assert audit[0].actor_user_id is None
    assert audit[0].changes == {
        "role": {"from": RoleEnum.SUPER_ADMIN, "to": RoleEnum.MANAGER},
        "sessions_ended": True,
    }


def test_revoking_a_user_who_is_not_an_admin_fails(seed: Seed, capsys: pytest.CaptureFixture[str]) -> None:
    owner = seed.owner("acme-dental")

    exit_code = main(["revoke-platform-admin", "--email", owner["email"], "--role", RoleEnum.MANAGER])

    assert exit_code == 1
    assert f"{owner['email']} is not a platform admin" in capsys.readouterr().err


def test_revoking_an_unknown_email_fails(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main(["revoke-platform-admin", "--email", "ghost@example.com", "--role", RoleEnum.VIEWER])

    assert exit_code == 1
    assert "No user has the email ghost@example.com" in capsys.readouterr().err


def test_the_parser_refuses_a_role_a_tenant_member_cannot_hold(seed: Seed) -> None:
    admin = make_platform_admin(seed)

    with pytest.raises(SystemExit) as refused:
        main(["revoke-platform-admin", "--email", admin.email, "--role", RoleEnum.SUPER_ADMIN])

    assert refused.value.code == 2


def test_the_parser_refuses_an_unknown_command() -> None:
    with pytest.raises(SystemExit) as refused:
        main(["promote-everyone"])

    assert refused.value.code == 2


def test_the_tenant_is_left_untouched_by_a_grant(seed: Seed) -> None:
    owner = seed.owner("acme-dental")
    before = rows(Tenant, Tenant.id == owner["tenant_id"])[0].is_active

    main(["grant-platform-admin", "--email", owner["email"]])

    assert rows(Tenant, Tenant.id == owner["tenant_id"])[0].is_active == before
