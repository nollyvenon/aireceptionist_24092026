"""Admin API tests: platform administration, suspension, soft delete, settings, notifications, audit trail"""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.models.organization import Organization
from app.models.user import User
from app.services.auth_service import AuthService


def create_admin_user(db, test_organization, role="admin"):
    """Create an admin user with a unique email in the test organization"""
    user = User(
        id=uuid4(),
        organization_id=test_organization.id,
        email=f"admin-{uuid4().hex[:12]}@test.com",
        password_hash=AuthService.hash_password("AdminPass123!"),
        first_name="Admin",
        last_name="User",
        role=role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _admin_headers(db, test_organization):
    admin = create_admin_user(db, test_organization)
    token = AuthService.create_access_token(data={"sub": str(admin.id), "email": admin.email})
    return admin, {"Authorization": f"Bearer {token}"}


def _other_organization(db):
    org = Organization(
        id=uuid4(),
        name="Other Organization",
        slug=f"other-{uuid4().hex[:8]}",
        email="other@org.com",
        phone="+1999999999",
        website="https://other.example",
        timezone="UTC",
        plan="professional",
        ai_enabled=True,
        voice_enabled=True,
        whatsapp_enabled=False,
        automation_enabled=True,
    )
    db.add(org)
    db.commit()
    return org


def _non_admin_headers(db, test_organization):
    user = create_admin_user(db, test_organization, role="staff")
    token = AuthService.create_access_token(data={"sub": str(user.id), "email": user.email})
    return {"Authorization": f"Bearer {token}"}


# --- Access control ------------------------------------------------------------

def test_non_admin_is_forbidden(client: TestClient, db, test_organization):
    response = client.get("/api/v1/admin/users", headers=_non_admin_headers(db, test_organization))
    assert response.status_code == 403


def test_unauthenticated_request_is_rejected(client: TestClient):
    response = client.get("/api/v1/admin/usage-stats")
    assert response.status_code in (401, 403)


# --- Organizations -------------------------------------------------------------

def test_list_all_organizations(client: TestClient, db, test_organization):
    _, headers = _admin_headers(db, test_organization)
    response = client.get("/api/v1/admin/tenants", headers=headers)

    assert response.status_code == 200
    ids = [o["id"] for o in response.json()]
    assert str(test_organization.id) in ids


def test_suspend_and_reinstate_organization(client: TestClient, db, test_organization):
    _, headers = _admin_headers(db, test_organization)
    other = _other_organization(db)

    suspended = client.post(
        f"/api/v1/admin/tenants/{other.id}/suspend", headers=headers, params={"reason": "Fraud review"}
    )
    assert suspended.status_code == 200
    db.refresh(other)
    assert other.is_suspended is True
    assert other.suspension_reason == "Fraud review"

    again = client.post(f"/api/v1/admin/tenants/{other.id}/reinstate", headers=headers)
    assert again.status_code == 200
    db.refresh(other)
    assert other.is_suspended is False
    assert other.suspension_reason is None


def test_reinstate_when_not_suspended_returns_409(client: TestClient, db, test_organization):
    _, headers = _admin_headers(db, test_organization)
    other = _other_organization(db)
    response = client.post(f"/api/v1/admin/tenants/{other.id}/reinstate", headers=headers)
    assert response.status_code == 409


def test_suspended_organization_users_are_blocked(client: TestClient, db, test_organization):
    user = create_admin_user(db, test_organization, role="staff")
    token = AuthService.create_access_token(data={"sub": str(user.id), "email": user.email})
    test_organization.is_suspended = True
    test_organization.suspension_reason = "Non-payment"
    db.commit()

    response = client.get("/api/v1/settings", params={"token": token})
    assert response.status_code == 403
    assert "suspended" in response.json()["detail"].lower()


def test_delete_other_organization_soft_deletes_and_deactivates_users(client: TestClient, db, test_organization):
    _, headers = _admin_headers(db, test_organization)
    other = _other_organization(db)
    member = User(
        id=uuid4(), organization_id=other.id, email=f"member-{uuid4().hex[:8]}@other.com",
        password_hash=AuthService.hash_password("MemberPass123!"), first_name="M", last_name="B",
        role="staff", is_active=True,
    )
    db.add(member)
    db.commit()

    response = client.delete(f"/api/v1/admin/organizations/{other.id}", headers=headers)

    assert response.status_code == 200
    assert response.json()["users_deactivated"] == 1
    db.refresh(other)
    db.refresh(member)
    assert other.deleted_at is not None
    assert other.is_suspended is True
    assert member.is_active is False
    # The row is kept, so the organization is still in the database for audit
    assert db.query(Organization).filter(Organization.id == other.id).count() == 1


def test_admin_cannot_delete_own_organization(client: TestClient, db, test_organization):
    _, headers = _admin_headers(db, test_organization)
    response = client.delete(f"/api/v1/admin/organizations/{test_organization.id}", headers=headers)
    assert response.status_code == 400


def test_deleted_organization_is_not_found_for_admin_actions(client: TestClient, db, test_organization):
    _, headers = _admin_headers(db, test_organization)
    other = _other_organization(db)
    client.delete(f"/api/v1/admin/organizations/{other.id}", headers=headers)

    response = client.post(f"/api/v1/admin/tenants/{other.id}/reinstate", headers=headers)
    assert response.status_code == 404


# --- Users ---------------------------------------------------------------------

def test_list_all_users(client: TestClient, db, test_organization):
    _, headers = _admin_headers(db, test_organization)
    response = client.get("/api/v1/admin/users", headers=headers)

    assert response.status_code == 200
    rows = response.json()
    assert len(rows) >= 1
    assert all("password_hash" not in row for row in rows)


def test_list_users_validates_paging(client: TestClient, db, test_organization):
    _, headers = _admin_headers(db, test_organization)
    response = client.get("/api/v1/admin/users", headers=headers, params={"limit": 0})
    assert response.status_code == 422


def test_get_user_details_admin(client: TestClient, db, test_organization, test_user):
    _, headers = _admin_headers(db, test_organization)
    response = client.get(f"/api/v1/admin/users/{test_user.id}", headers=headers)

    assert response.status_code == 200
    assert response.json()["email"] == test_user.email


def test_get_unknown_user_returns_404(client: TestClient, db, test_organization):
    _, headers = _admin_headers(db, test_organization)
    response = client.get(f"/api/v1/admin/users/{uuid4()}", headers=headers)
    assert response.status_code == 404


def test_update_user_status(client: TestClient, db, test_organization, test_user):
    _, headers = _admin_headers(db, test_organization)
    response = client.put(
        f"/api/v1/admin/users/{test_user.id}/status", headers=headers, json={"is_active": False}
    )

    assert response.status_code == 200
    assert response.json()["is_active"] is False


def test_update_user_status_rejects_non_boolean(client: TestClient, db, test_organization, test_user):
    _, headers = _admin_headers(db, test_organization)
    response = client.put(f"/api/v1/admin/users/{test_user.id}/status", headers=headers, json={"is_active": "no"})
    assert response.status_code == 422


def test_admin_cannot_deactivate_self(client: TestClient, db, test_organization):
    admin, headers = _admin_headers(db, test_organization)
    response = client.put(f"/api/v1/admin/users/{admin.id}/status", headers=headers, json={"is_active": False})
    assert response.status_code == 400


def test_suspend_user_records_reason(client: TestClient, db, test_organization, test_user):
    _, headers = _admin_headers(db, test_organization)
    response = client.post(
        f"/api/v1/admin/users/{test_user.id}/suspend", headers=headers, json={"reason": "Violation of terms"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["is_active"] is False
    assert body["suspension_reason"] == "Violation of terms"
    db.refresh(test_user)
    assert test_user.is_active is False
    assert test_user.suspension_reason == "Violation of terms"


def test_suspend_user_requires_reason(client: TestClient, db, test_organization, test_user):
    _, headers = _admin_headers(db, test_organization)
    response = client.post(f"/api/v1/admin/users/{test_user.id}/suspend", headers=headers, json={"reason": "  "})
    assert response.status_code == 422


def test_admin_cannot_suspend_self(client: TestClient, db, test_organization):
    admin, headers = _admin_headers(db, test_organization)
    response = client.post(f"/api/v1/admin/users/{admin.id}/suspend", headers=headers, json={"reason": "oops"})
    assert response.status_code == 400


# --- Usage, settings, notifications, audit -------------------------------------

def test_get_usage_statistics(client: TestClient, db, test_organization):
    _, headers = _admin_headers(db, test_organization)
    response = client.get("/api/v1/admin/usage-stats", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["organizations"] >= 1
    assert body["users"] >= body["active_users"]


def test_get_system_settings_defaults(client: TestClient, db, test_organization):
    _, headers = _admin_headers(db, test_organization)
    response = client.get("/api/v1/admin/system-settings", headers=headers)

    assert response.status_code == 200
    assert response.json() == {"maintenance_mode": False, "max_organizations": 1000}


def test_update_system_settings_persists(client: TestClient, db, test_organization):
    _, headers = _admin_headers(db, test_organization)
    response = client.put(
        "/api/v1/admin/system-settings", headers=headers,
        json={"maintenance_mode": True, "max_organizations": 50},
    )
    assert response.status_code == 200
    assert response.json() == {"maintenance_mode": True, "max_organizations": 50}

    read = client.get("/api/v1/admin/system-settings", headers=headers)
    assert read.json()["maintenance_mode"] is True


@pytest.mark.parametrize("payload", [
    {"unknown_setting": 1},
    {"maintenance_mode": "yes"},
    {"max_organizations": 0},
    {"max_organizations": True},
])
def test_update_system_settings_rejects_invalid(client: TestClient, db, test_organization, payload):
    _, headers = _admin_headers(db, test_organization)
    response = client.put("/api/v1/admin/system-settings", headers=headers, json=payload)
    assert response.status_code == 422


def test_send_system_notification_all_users(client: TestClient, db, test_organization):
    _, headers = _admin_headers(db, test_organization)
    response = client.post(
        "/api/v1/admin/notifications", headers=headers,
        json={"message": "System maintenance scheduled", "target": "all_users"},
    )

    assert response.status_code == 201
    assert response.json()["target"] == "all_users"
    listed = client.get("/api/v1/admin/notifications", headers=headers).json()
    assert listed[0]["message"] == "System maintenance scheduled"


def test_send_notification_to_organization(client: TestClient, db, test_organization):
    _, headers = _admin_headers(db, test_organization)
    response = client.post(
        "/api/v1/admin/notifications", headers=headers,
        json={"message": "Hello org", "target": f"organization:{test_organization.id}"},
    )
    assert response.status_code == 201


def test_send_notification_rejects_bad_target(client: TestClient, db, test_organization):
    _, headers = _admin_headers(db, test_organization)
    response = client.post(
        "/api/v1/admin/notifications", headers=headers, json={"message": "x", "target": "everyone"}
    )
    assert response.status_code == 422


def test_send_notification_to_unknown_organization_returns_404(client: TestClient, db, test_organization):
    _, headers = _admin_headers(db, test_organization)
    response = client.post(
        "/api/v1/admin/notifications", headers=headers,
        json={"message": "x", "target": f"organization:{uuid4()}"},
    )
    assert response.status_code == 404


def test_admin_actions_are_written_to_audit_log(client: TestClient, db, test_organization, test_user):
    admin, headers = _admin_headers(db, test_organization)
    client.post(f"/api/v1/admin/users/{test_user.id}/suspend", headers=headers, json={"reason": "Audit me"})
    client.put("/api/v1/admin/system-settings", headers=headers, json={"maintenance_mode": True})

    response = client.get("/api/v1/admin/audit-logs", headers=headers)

    assert response.status_code == 200
    actions = [entry["action"] for entry in response.json()]
    assert "user.suspended" in actions
    assert "system_settings.updated" in actions
    suspended = next(e for e in response.json() if e["action"] == "user.suspended")
    assert suspended["actor_user_id"] == str(admin.id)
    assert suspended["target_id"] == str(test_user.id)
    assert suspended["details"] == {"reason": "Audit me"}

