"""Role matrix: each write endpoint allows exactly the roles its permission set grants.

The expected sets are written out per row, so a route that drops its require_role
check, or a permission set that changes by accident, fails the matrix. Owners and
managers are the only roles that delete; receptionists, sales and support can write;
viewers can read and write nothing.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Callable

import pytest
from fastapi.testclient import TestClient

from app.models.models import RoleEnum
from tests.support import Seed

WRITERS = {RoleEnum.TENANT_OWNER, RoleEnum.MANAGER, RoleEnum.RECEPTIONIST, RoleEnum.SALES, RoleEnum.SUPPORT}
DELETERS = {RoleEnum.TENANT_OWNER, RoleEnum.MANAGER}
CONFIGURERS = {RoleEnum.TENANT_OWNER, RoleEnum.MANAGER}
ALL_TENANT_ROLES = [
    RoleEnum.TENANT_OWNER,
    RoleEnum.MANAGER,
    RoleEnum.RECEPTIONIST,
    RoleEnum.SALES,
    RoleEnum.SUPPORT,
    RoleEnum.VIEWER,
]


def _contact_body(_seed_ids: dict) -> dict:
    return {"first_name": "Matrix"}


def _company_body(_seed_ids: dict) -> dict:
    return {"name": "Matrix Co"}


def _lead_body(_seed_ids: dict) -> dict:
    return {"first_name": "Matrix", "source": "web"}


def _task_body(_seed_ids: dict) -> dict:
    return {"title": "Matrix task"}


def _appointment_body(seed_ids: dict) -> dict:
    start = datetime.now(timezone.utc) + timedelta(days=1)
    return {
        "contact_id": seed_ids["contact_id"],
        "title": "Matrix appointment",
        "start_time": start.isoformat(),
        "end_time": (start + timedelta(hours=1)).isoformat(),
    }


def _agent_body(_seed_ids: dict) -> dict:
    return {"name": "Matrix agent"}


# (label, create path, body builder, roles allowed to create)
CREATE_CASES: list[tuple[str, str, Callable[[dict], dict], set[str]]] = [
    ("contacts", "/api/v1/contacts", _contact_body, WRITERS),
    ("companies", "/api/v1/companies", _company_body, WRITERS),
    ("leads", "/api/v1/leads", _lead_body, WRITERS),
    ("tasks", "/api/v1/tasks", _task_body, WRITERS),
    ("appointments", "/api/v1/appointments", _appointment_body, WRITERS),
    ("agents", "/api/v1/agents", _agent_body, CONFIGURERS),
]

# (label, collection path, create body builder, roles allowed to delete)
DELETE_CASES: list[tuple[str, str, Callable[[dict], dict], set[str]]] = [
    ("contacts", "/api/v1/contacts", _contact_body, DELETERS),
    ("companies", "/api/v1/companies", _company_body, DELETERS),
    ("leads", "/api/v1/leads", _lead_body, DELETERS),
    ("tasks", "/api/v1/tasks", _task_body, DELETERS),
    ("appointments", "/api/v1/appointments", _appointment_body, DELETERS),
]


def _member_headers(client: TestClient, seed: Seed, owner: dict, role: str, slug: str) -> dict:
    email = seed.member(owner["tenant_id"], role, slug)
    return Seed.headers(seed.login(email))


def _seed_ids(seed: Seed, owner: dict) -> dict:
    return {"contact_id": str(seed.contact(owner["tenant_id"], "Anchor"))}


@pytest.mark.parametrize("role", ALL_TENANT_ROLES)
@pytest.mark.parametrize("label, path, body_for, allowed", CREATE_CASES, ids=[c[0] for c in CREATE_CASES])
def test_create_permission_matrix(
    client: TestClient, seed: Seed, role: str, label: str, path: str, body_for, allowed: set[str]
) -> None:
    owner = seed.owner(f"matrix-create-{label}-{role.replace("_", "-")}")
    headers = _member_headers(client, seed, owner, role, f"matrix-create-{label}-{role.replace("_", "-")}")

    response = client.post(path, json=body_for(_seed_ids(seed, owner)), headers=headers)

    if role in allowed:
        assert response.status_code in (200, 201), f"{role} should create {label}: {response.text}"
    else:
        assert response.status_code == 403, f"{role} should not create {label}, got {response.status_code}"


@pytest.mark.parametrize("role", ALL_TENANT_ROLES)
@pytest.mark.parametrize("label, path, body_for, allowed", DELETE_CASES, ids=[c[0] for c in DELETE_CASES])
def test_delete_permission_matrix(
    client: TestClient, seed: Seed, role: str, label: str, path: str, body_for, allowed: set[str]
) -> None:
    owner = seed.owner(f"matrix-delete-{label}-{role.replace("_", "-")}")
    owner_headers = Seed.headers(owner["access_token"])
    created = client.post(path, json=body_for(_seed_ids(seed, owner)), headers=owner_headers)
    assert created.status_code in (200, 201), created.text
    record_id = created.json()["id"]
    headers = _member_headers(client, seed, owner, role, f"matrix-delete-{label}-{role.replace("_", "-")}")

    response = client.delete(f"{path}/{record_id}", headers=headers)

    if role in allowed:
        assert response.status_code in (200, 204), f"{role} should delete {label}: {response.text}"
    else:
        assert response.status_code == 403, f"{role} should not delete {label}, got {response.status_code}"
        still_there = client.get(f"{path}/{record_id}", headers=owner_headers)
        assert still_there.status_code == 200


@pytest.mark.parametrize("role", ALL_TENANT_ROLES)
def test_read_is_allowed_for_every_tenant_role(client: TestClient, seed: Seed, role: str) -> None:
    owner = seed.owner(f"matrix-read-{role.replace("_", "-")}")
    seed.contact(owner["tenant_id"], "Readable")
    headers = _member_headers(client, seed, owner, role, f"matrix-read-{role.replace("_", "-")}")

    response = client.get("/api/v1/contacts", headers=headers)

    assert response.status_code == 200, response.text
    assert response.json()["total"] == 1
