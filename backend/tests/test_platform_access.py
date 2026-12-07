"""Platform administration is reachable only by a platform admin: an active super_admin with two-factor on."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.models.models import RoleEnum, User
from tests.platform_support import make_platform_admin
from tests.support import Seed, update_row

FORBIDDEN_DETAIL = "Not enough permissions"

# Every platform route, as (method, path). The placeholder ids are never looked up: the access check runs first.
PLATFORM_ROUTES = [
    ("GET", "/api/v1/platform/tenants"),
    ("GET", f"/api/v1/platform/tenants/{uuid4()}"),
    ("POST", f"/api/v1/platform/tenants/{uuid4()}/suspend"),
    ("POST", f"/api/v1/platform/tenants/{uuid4()}/reactivate"),
    ("PUT", f"/api/v1/platform/tenants/{uuid4()}/plan"),
    ("GET", "/api/v1/platform/plans"),
    ("POST", "/api/v1/platform/plans"),
    ("PATCH", "/api/v1/platform/plans/starter"),
    ("GET", "/api/v1/platform/feature-flags"),
    ("PUT", "/api/v1/platform/feature-flags/new_feature"),
    ("PUT", f"/api/v1/platform/feature-flags/new_feature/tenants/{uuid4()}"),
    ("DELETE", f"/api/v1/platform/feature-flags/new_feature/tenants/{uuid4()}"),
    ("GET", "/api/v1/platform/system-logs"),
    ("GET", "/api/v1/platform/audit-logs"),
    ("GET", "/api/v1/platform/backups"),
]


def _request(client: TestClient, method: str, path: str, headers: dict | None = None):
    body = {} if method in {"POST", "PUT", "PATCH"} else None
    return client.request(method, path, headers=headers or {}, json=body)


def test_anonymous_request_is_refused_on_every_platform_route(client: TestClient) -> None:
    for method, path in PLATFORM_ROUTES:
        response = _request(client, method, path)
        assert response.status_code == 401, f"{method} {path} answered {response.status_code}"


@pytest.mark.parametrize(
    "role",
    [RoleEnum.TENANT_OWNER, RoleEnum.MANAGER, RoleEnum.RECEPTIONIST, RoleEnum.SALES, RoleEnum.SUPPORT, RoleEnum.VIEWER],
)
def test_tenant_members_are_forbidden_on_every_platform_route(client: TestClient, seed: Seed, role: str) -> None:
    owner = seed.owner("acme-access")
    if role == RoleEnum.TENANT_OWNER:
        token = owner["access_token"]
    else:
        token = seed.login(seed.member(owner["tenant_id"], role, "acme-access"))
    headers = Seed.headers(token)

    for method, path in PLATFORM_ROUTES:
        response = _request(client, method, path, headers)
        assert response.status_code == 403, f"{role} reached {method} {path}: {response.status_code}"
        assert response.json()["detail"] == FORBIDDEN_DETAIL


def test_platform_admin_with_two_factor_reaches_the_console(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed)

    response = client.get("/api/v1/platform/tenants", headers=admin.headers)

    assert response.status_code == 200
    assert response.json()["total"] >= 1


def test_platform_admin_without_two_factor_is_refused(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed, slug="ops-no-mfa", two_factor=False)

    response = client.get("/api/v1/platform/tenants", headers=admin.headers)

    assert response.status_code == 403
    assert "Two-factor authentication must be enabled" in response.json()["detail"]


def test_two_factor_requirement_can_be_switched_off_by_the_operator(
    client: TestClient, seed: Seed, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "PLATFORM_ADMIN_REQUIRE_MFA", False)
    admin = make_platform_admin(seed, slug="ops-relaxed", two_factor=False)

    response = client.get("/api/v1/platform/tenants", headers=admin.headers)

    assert response.status_code == 200


def test_a_suspended_admin_workspace_is_refused_platform_access(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed, slug="ops-suspended")
    seed.set_tenant_active(admin.tenant_id, False)

    response = client.get("/api/v1/platform/tenants", headers=admin.headers)

    assert response.status_code == 401


def test_a_demoted_admin_loses_platform_access_on_the_next_request(client: TestClient, seed: Seed) -> None:
    admin = make_platform_admin(seed, slug="ops-demoted")
    update_row(User, admin.user_id, role=RoleEnum.MANAGER)

    response = client.get("/api/v1/platform/tenants", headers=admin.headers)

    assert response.status_code == 403
    assert response.json()["detail"] == FORBIDDEN_DETAIL
