"""Tenant administration: search, usage, suspension, reactivation and plan changes, with audit rows for each change."""

from datetime import timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from app.models.models import PlatformAuditLog, SystemLog, Tenant
from tests.platform_support import (
    add_outbound_sms,
    admin_get,
    admin_patch,
    admin_post,
    admin_put,
    make_platform_admin,
    plan_body,
    tenant_id_for,
)
from tests.support import TEST_PASSWORD, Seed, rows, update_row, utc_now_naive

ADMIN_REFUSED = "Request refused: tenant is suspended"


# ---------- Listing and search ----------

def test_list_returns_every_tenant_with_a_total(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    seed.owner("acme-dental")
    seed.owner("globex")

    response = admin_get(client, admin, "/tenants")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert {item["slug"] for item in body["items"]} == {"voicedesk-ops", "acme-dental", "globex"}
    assert body["limit"] == 50
    assert body["offset"] == 0


def test_search_matches_name_slug_and_email_without_regard_to_case(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    seed.owner("acme-dental")
    seed.owner("globex")

    by_slug = admin_get(client, admin, "/tenants", params={"q": "ACME-dental"}).json()
    by_email = admin_get(client, admin, "/tenants", params={"q": "owner@globex"}).json()
    by_name = admin_get(client, admin, "/tenants", params={"q": "  globex ltd  "}).json()

    assert [item["slug"] for item in by_slug["items"]] == ["acme-dental"]
    assert [item["slug"] for item in by_email["items"]] == ["globex"]
    assert [item["slug"] for item in by_name["items"]] == ["globex"]


def test_search_treats_wildcard_characters_as_plain_text(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    seed.owner("acme-dental")

    percent = admin_get(client, admin, "/tenants", params={"q": "%"}).json()
    underscore = admin_get(client, admin, "/tenants", params={"q": "_"}).json()

    assert percent["total"] == 0
    assert underscore["total"] == 0


def test_status_filter_separates_active_and_suspended_tenants(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    seed.owner("acme-dental")
    seed.owner("globex")
    seed.set_tenant_active(tenant_id_for("globex"), False)

    suspended = admin_get(client, admin, "/tenants", params={"status": "suspended"}).json()
    active = admin_get(client, admin, "/tenants", params={"status": "active"}).json()
    rejected = admin_get(client, admin, "/tenants", params={"status": "paused"})

    assert [item["slug"] for item in suspended["items"]] == ["globex"]
    assert {item["slug"] for item in active["items"]} == {"voicedesk-ops", "acme-dental"}
    assert rejected.status_code == 422


def test_plan_filter_returns_tenants_on_that_plan(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    seed.owner("acme-dental")
    seed.owner("globex")
    update_row(Tenant, tenant_id_for("acme-dental"), plan="business")

    response = admin_get(client, admin, "/tenants", params={"plan": "business"}).json()

    assert [item["slug"] for item in response["items"]] == ["acme-dental"]


def test_pagination_returns_the_requested_window_and_the_full_total(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    seed.owner("acme-dental")
    seed.owner("globex")

    page = admin_get(client, admin, "/tenants", params={"limit": 1, "offset": 2}).json()

    assert page["total"] == 3
    assert len(page["items"]) == 1
    assert page["limit"] == 1
    assert page["offset"] == 2


# ---------- Detail and usage ----------

def test_detail_shows_plan_limits_usage_and_effective_flags(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    acme = seed.owner("acme-dental")
    tenant_id = acme["tenant_id"]
    assert admin_post(client, admin, "/plans", plan_body("starter")).status_code == 201

    seed.call(tenant_id)
    seed.call(tenant_id, started_at=utc_now_naive() - timedelta(days=60))
    add_outbound_sms(tenant_id, seed.contact(tenant_id), 2)
    admin_put(client, admin, "/feature-flags/new_checkout", {"is_enabled": False, "description": "Checkout v2"})
    admin_put(client, admin, f"/feature-flags/new_checkout/tenants/{tenant_id}", {"is_enabled": True})

    response = admin_get(client, admin, f"/tenants/{tenant_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["slug"] == "acme-dental"
    assert body["usage"]["calls_this_month"] == 1
    assert body["usage"]["calls_limit"] == 500
    assert body["usage"]["sms_sent_this_month"] == 2
    assert body["usage"]["sms_limit"] == 200
    assert body["usage"]["active_seats"] == 1
    assert body["usage"]["seat_limit"] == 3
    assert body["usage"]["phone_numbers"] == 0
    assert body["flags"] == {"new_checkout": True}


def test_detail_reports_no_limits_when_the_tenant_plan_is_not_in_the_catalogue(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    tenant_id = seed.owner("acme-dental")["tenant_id"]

    body = admin_get(client, admin, f"/tenants/{tenant_id}").json()

    assert body["usage"]["calls_limit"] is None
    assert body["usage"]["sms_limit"] is None
    assert body["usage"]["seat_limit"] is None
    assert body["flags"] == {}


def test_unknown_tenant_is_not_found_on_every_tenant_action(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    missing = uuid4()

    responses = [
        admin_get(client, admin, f"/tenants/{missing}"),
        admin_post(client, admin, f"/tenants/{missing}/suspend", {"reason": "Unknown tenant"}),
        admin_post(client, admin, f"/tenants/{missing}/reactivate"),
        admin_put(client, admin, f"/tenants/{missing}/plan", {"plan": "starter"}),
    ]

    assert [response.status_code for response in responses] == [404, 404, 404, 404]


# ---------- Suspension ----------

def test_suspend_records_the_reason_timestamp_and_a_platform_audit_row(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    tenant_id = seed.owner("acme-dental")["tenant_id"]

    response = admin_post(
        client, admin, f"/tenants/{tenant_id}/suspend", {"reason": "  Unpaid invoices for two months  "}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["is_active"] is False
    assert body["suspension_reason"] == "Unpaid invoices for two months"
    assert body["suspended_at"] is not None

    audit = rows(PlatformAuditLog, PlatformAuditLog.action == "tenant.suspended")
    assert len(audit) == 1
    entry = audit[0]
    assert entry.actor_user_id == admin.user_id
    assert entry.tenant_id == tenant_id
    assert entry.target_type == "tenant"
    assert entry.target_id == str(tenant_id)
    assert entry.changes == {
        "is_active": {"from": True, "to": False},
        "reason": "Unpaid invoices for two months",
    }
    assert entry.user_agent == "testclient"

    lifecycle = rows(SystemLog, SystemLog.component == "tenant.lifecycle")
    assert len(lifecycle) == 1
    assert lifecycle[0].level == "warning"
    assert lifecycle[0].tenant_id == tenant_id


def test_suspension_refuses_existing_tokens_logins_and_refreshes(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    acme = seed.owner("acme-dental")
    headers = Seed.headers(acme["access_token"])
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200

    admin_post(client, admin, f"/tenants/{acme['tenant_id']}/suspend", {"reason": "Fraud review"})

    me = client.get("/api/v1/auth/me", headers=headers)
    features = client.get("/api/v1/features", headers=headers)
    login = client.post("/api/v1/auth/login", json={"email": acme["email"], "password": TEST_PASSWORD})
    refresh = client.post("/api/v1/auth/refresh", json={"refresh_token": acme["refresh_token"]})

    assert me.status_code == 401
    assert features.status_code == 401
    assert login.status_code == 403
    assert login.json()["detail"] == "Account is inactive"
    assert refresh.status_code == 401

    refusals = rows(SystemLog, SystemLog.component == "tenant.access")
    assert {entry.details["source"] for entry in refusals} == {"api", "login", "refresh"}
    assert all(entry.message == ADMIN_REFUSED for entry in refusals)
    assert all(entry.tenant_id == acme["tenant_id"] for entry in refusals)


def test_reactivation_restores_access_and_clears_the_suspension(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    acme = seed.owner("acme-dental")
    headers = Seed.headers(acme["access_token"])
    admin_post(client, admin, f"/tenants/{acme['tenant_id']}/suspend", {"reason": "Fraud review"})
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401

    response = admin_post(client, admin, f"/tenants/{acme['tenant_id']}/reactivate")

    assert response.status_code == 200
    body = response.json()
    assert body["is_active"] is True
    assert body["suspended_at"] is None
    assert body["suspension_reason"] is None
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200

    audit = rows(PlatformAuditLog, PlatformAuditLog.action == "tenant.reactivated")
    assert len(audit) == 1
    assert audit[0].changes == {
        "is_active": {"from": False, "to": True},
        "cleared_reason": "Fraud review",
    }


def test_an_admin_cannot_suspend_the_workspace_they_administer_from(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)

    response = admin_post(client, admin, f"/tenants/{admin.tenant_id}/suspend", {"reason": "Self inflicted"})

    assert response.status_code == 409
    assert "cannot suspend the workspace" in response.json()["detail"]
    assert rows(Tenant, Tenant.id == admin.tenant_id)[0].is_active is True


def test_suspending_a_suspended_tenant_conflicts(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    tenant_id = seed.owner("acme-dental")["tenant_id"]
    admin_post(client, admin, f"/tenants/{tenant_id}/suspend", {"reason": "First suspension"})

    response = admin_post(client, admin, f"/tenants/{tenant_id}/suspend", {"reason": "Second suspension"})

    assert response.status_code == 409
    assert response.json()["detail"] == "Tenant is already suspended"


def test_reactivating_an_active_tenant_conflicts(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    tenant_id = seed.owner("acme-dental")["tenant_id"]

    response = admin_post(client, admin, f"/tenants/{tenant_id}/reactivate")

    assert response.status_code == 409
    assert response.json()["detail"] == "Tenant is not suspended"


def test_suspend_requires_a_reason_of_real_content(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    tenant_id = seed.owner("acme-dental")["tenant_id"]

    missing = admin_post(client, admin, f"/tenants/{tenant_id}/suspend", {})
    short = admin_post(client, admin, f"/tenants/{tenant_id}/suspend", {"reason": "ab"})
    blank = admin_post(client, admin, f"/tenants/{tenant_id}/suspend", {"reason": "    "})

    assert missing.status_code == 422
    assert short.status_code == 422
    assert blank.status_code == 422
    assert rows(Tenant, Tenant.id == tenant_id)[0].is_active is True


# ---------- Plan changes ----------

def test_changing_a_tenant_plan_writes_an_audit_row_with_both_values(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    tenant_id = seed.owner("acme-dental")["tenant_id"]
    admin_post(client, admin, "/plans", plan_body("growth", sort_order=2))

    response = admin_put(client, admin, f"/tenants/{tenant_id}/plan", {"plan": "growth"})

    assert response.status_code == 200
    assert response.json()["plan"] == "growth"
    audit = rows(PlatformAuditLog, PlatformAuditLog.action == "tenant.plan_changed")
    assert len(audit) == 1
    assert audit[0].changes == {"plan": {"from": "starter", "to": "growth"}}


def test_a_tenant_plan_change_is_refused_when_the_plan_is_unknown_inactive_or_current(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    tenant_id = seed.owner("acme-dental")["tenant_id"]
    admin_post(client, admin, "/plans", plan_body("starter"))
    admin_post(client, admin, "/plans", plan_body("growth"))
    admin_patch(client, admin, "/plans/growth", {"is_active": False})

    unknown = admin_put(client, admin, f"/tenants/{tenant_id}/plan", {"plan": "platinum"})
    inactive = admin_put(client, admin, f"/tenants/{tenant_id}/plan", {"plan": "growth"})
    malformed = admin_put(client, admin, f"/tenants/{tenant_id}/plan", {"plan": "Not A Code!"})
    current = admin_put(client, admin, f"/tenants/{tenant_id}/plan", {"plan": "starter"})

    assert unknown.status_code == 422
    assert inactive.status_code == 422
    assert malformed.status_code == 422
    assert current.status_code == 409
    assert rows(Tenant, Tenant.id == tenant_id)[0].plan == "starter"
    assert rows(PlatformAuditLog, PlatformAuditLog.action == "tenant.plan_changed") == []
