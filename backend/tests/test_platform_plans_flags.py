"""Plan catalogue and feature flags: validation, audit rows, and the effective value each tenant sees."""

from uuid import uuid4

from fastapi.testclient import TestClient

from app.models.models import PlatformAuditLog
from tests.platform_support import (
    admin_delete,
    admin_get,
    admin_patch,
    admin_post,
    admin_put,
    make_platform_admin,
    plan_body,
)
from tests.support import Seed, rows


def _audit(action: str) -> list[PlatformAuditLog]:
    return rows(PlatformAuditLog, PlatformAuditLog.action == action)


# ---------- Plan catalogue ----------

def test_a_plan_is_created_and_listed_with_its_limits(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)

    created = admin_post(client, admin, "/plans", plan_body("growth", max_seats=12))

    assert created.status_code == 201
    body = created.json()
    assert body["code"] == "growth"
    assert body["max_seats"] == 12
    assert body["is_active"] is True
    assert body["monthly_price_cents"] == 4900

    listed = admin_get(client, admin, "/plans").json()
    assert [plan["code"] for plan in listed] == ["growth"]
    assert _audit("plan.created")[0].changes["created"]["calls_per_month"] == 500


def test_a_duplicate_plan_code_conflicts_and_invalid_plans_are_rejected(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    admin_post(client, admin, "/plans", plan_body("growth"))

    duplicate = admin_post(client, admin, "/plans", plan_body("growth"))
    bad_code = admin_post(client, admin, "/plans", plan_body("Growth Plan"))
    no_seats = admin_post(client, admin, "/plans", plan_body("seatless", max_seats=0))
    negative_price = admin_post(client, admin, "/plans", plan_body("cheap", monthly_price_cents=-1))
    bad_currency = admin_post(client, admin, "/plans", plan_body("eur", currency="eur"))

    assert duplicate.status_code == 409
    assert bad_code.status_code == 422
    assert no_seats.status_code == 422
    assert negative_price.status_code == 422
    assert bad_currency.status_code == 422


def test_inactive_plans_are_hidden_only_when_asked(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    admin_post(client, admin, "/plans", plan_body("growth"))
    admin_post(client, admin, "/plans", plan_body("legacy", sort_order=9))
    admin_patch(client, admin, "/plans/legacy", {"is_active": False})

    everything = admin_get(client, admin, "/plans").json()
    offered = admin_get(client, admin, "/plans", params={"include_inactive": False}).json()

    assert [plan["code"] for plan in everything] == ["growth", "legacy"]
    assert [plan["code"] for plan in offered] == ["growth"]


def test_a_plan_update_changes_only_the_fields_sent_and_audits_the_difference(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    admin_post(client, admin, "/plans", plan_body("growth"))

    response = admin_patch(client, admin, "/plans/growth", {"name": "Growth Plus", "monthly_price_cents": None})

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Growth Plus"
    assert body["monthly_price_cents"] is None
    assert body["calls_per_month"] == 500
    update = _audit("plan.updated")
    assert len(update) == 1
    assert update[0].changes == {
        "name": {"from": "Growth", "to": "Growth Plus"},
        "monthly_price_cents": {"from": 4900, "to": None},
    }


def test_an_empty_plan_update_still_writes_an_audit_row_with_no_changes(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    admin_post(client, admin, "/plans", plan_body("growth"))

    response = admin_patch(client, admin, "/plans/growth", {})

    assert response.status_code == 200
    assert _audit("plan.updated")[0].changes == {}


def test_updating_an_unknown_plan_is_not_found(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)

    response = admin_patch(client, admin, "/plans/nope", {"name": "Nope"})

    assert response.status_code == 404


def test_a_plan_update_rejects_invalid_values(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    admin_post(client, admin, "/plans", plan_body("growth"))

    response = admin_patch(client, admin, "/plans/growth", {"max_seats": 0, "name": ""})

    assert response.status_code == 422


# ---------- Feature flags ----------

def test_a_flag_is_created_then_its_global_value_is_changed(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)

    created = admin_put(client, admin, "/feature-flags/new_checkout", {"is_enabled": False, "description": "Checkout v2"})
    changed = admin_put(client, admin, "/feature-flags/new_checkout", {"is_enabled": True})

    assert created.status_code == 200
    assert created.json()["description"] == "Checkout v2"
    assert created.json()["overrides"] == []
    assert changed.status_code == 200
    assert changed.json()["is_enabled"] is True
    assert changed.json()["description"] == "Checkout v2"
    assert _audit("feature_flag.created")[0].changes == {
        "created": {"description": "Checkout v2", "is_enabled": False}
    }
    assert _audit("feature_flag.updated")[0].changes == {"is_enabled": {"from": False, "to": True}}


def test_a_flag_key_must_match_the_naming_rule(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)

    upper = admin_put(client, admin, "/feature-flags/NewCheckout", {"is_enabled": True})
    short = admin_put(client, admin, "/feature-flags/ab", {"is_enabled": True})
    digit_first = admin_put(client, admin, "/feature-flags/1beta", {"is_enabled": True})

    assert upper.status_code == 422
    assert short.status_code == 422
    assert digit_first.status_code == 422


def test_flags_are_listed_in_key_order_with_their_overrides(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    tenant_id = seed.owner("acme-dental")["tenant_id"]
    admin_put(client, admin, "/feature-flags/zeta_flag", {"is_enabled": False})
    admin_put(client, admin, "/feature-flags/alpha_flag", {"is_enabled": True})
    admin_put(client, admin, f"/feature-flags/zeta_flag/tenants/{tenant_id}", {"is_enabled": True})

    listed = admin_get(client, admin, "/feature-flags").json()

    assert [flag["key"] for flag in listed] == ["alpha_flag", "zeta_flag"]
    assert listed[1]["overrides"] == [{"tenant_id": str(tenant_id), "is_enabled": True}]


def test_an_override_changes_the_value_only_for_its_tenant(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    acme = seed.owner("acme-dental")
    globex = seed.owner("globex")
    admin_put(client, admin, "/feature-flags/new_checkout", {"is_enabled": False})

    response = admin_put(
        client, admin, f"/feature-flags/new_checkout/tenants/{acme['tenant_id']}", {"is_enabled": True}
    )

    assert response.status_code == 200
    assert response.json()["overrides"] == [{"tenant_id": str(acme["tenant_id"]), "is_enabled": True}]
    acme_flags = client.get("/api/v1/features", headers=Seed.headers(acme["access_token"])).json()
    globex_flags = client.get("/api/v1/features", headers=Seed.headers(globex["access_token"])).json()
    assert acme_flags == {"flags": {"new_checkout": True}}
    assert globex_flags == {"flags": {"new_checkout": False}}


def test_changing_an_override_audits_the_before_and_after_values(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    acme = seed.owner("acme-dental")
    admin_put(client, admin, "/feature-flags/new_checkout", {"is_enabled": False})
    path = f"/feature-flags/new_checkout/tenants/{acme['tenant_id']}"
    admin_put(client, admin, path, {"is_enabled": True})

    admin_put(client, admin, path, {"is_enabled": False})

    overrides = _audit("feature_flag.override_set")
    assert [entry.changes for entry in overrides] == [
        {"is_enabled": {"from": None, "to": True}},
        {"is_enabled": {"from": True, "to": False}},
    ]
    assert all(entry.tenant_id == acme["tenant_id"] for entry in overrides)


def test_removing_an_override_returns_the_tenant_to_the_global_value(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    acme = seed.owner("acme-dental")
    admin_put(client, admin, "/feature-flags/new_checkout", {"is_enabled": False})
    path = f"/feature-flags/new_checkout/tenants/{acme['tenant_id']}"
    admin_put(client, admin, path, {"is_enabled": True})

    removed = admin_delete(client, admin, path)

    assert removed.status_code == 200
    assert removed.json()["overrides"] == []
    flags = client.get("/api/v1/features", headers=Seed.headers(acme["access_token"])).json()
    assert flags == {"flags": {"new_checkout": False}}
    assert _audit("feature_flag.override_removed")[0].changes == {"is_enabled": {"from": True, "to": None}}


def test_override_errors_are_not_found_and_a_missing_override_cannot_be_removed(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)
    acme = seed.owner("acme-dental")
    admin_put(client, admin, "/feature-flags/new_checkout", {"is_enabled": False})

    unknown_flag = admin_put(client, admin, f"/feature-flags/nothing_here/tenants/{acme['tenant_id']}", {"is_enabled": True})
    unknown_tenant = admin_put(client, admin, f"/feature-flags/new_checkout/tenants/{uuid4()}", {"is_enabled": True})
    nothing_to_remove = admin_delete(client, admin, f"/feature-flags/new_checkout/tenants/{acme['tenant_id']}")
    remove_unknown_flag = admin_delete(client, admin, f"/feature-flags/nothing_here/tenants/{acme['tenant_id']}")

    assert unknown_flag.status_code == 404
    assert unknown_tenant.status_code == 404
    assert nothing_to_remove.status_code == 404
    assert remove_unknown_flag.status_code == 404
    assert _audit("feature_flag.override_set") == []
