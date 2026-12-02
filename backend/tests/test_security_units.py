import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.security.security import require_permission, require_role


def test_require_role_admits_only_the_listed_roles() -> None:
    checker = require_role("manager", "tenant_owner")
    manager = SimpleNamespace(role="manager")

    assert asyncio.run(checker(current_user=manager)) is manager
    with pytest.raises(HTTPException) as denied:
        asyncio.run(checker(current_user=SimpleNamespace(role="viewer")))
    assert denied.value.status_code == 403
    assert denied.value.detail == "Not enough permissions"


def test_require_permission_needs_the_flag_to_be_true() -> None:
    checker = require_permission("manage_billing")
    allowed = SimpleNamespace(permissions={"manage_billing": True})

    assert asyncio.run(checker(current_user=allowed)) is allowed
    for permissions in ({"manage_billing": False}, {}, None):
        with pytest.raises(HTTPException) as denied:
            asyncio.run(checker(current_user=SimpleNamespace(permissions=permissions)))
        assert denied.value.status_code == 403
        assert denied.value.detail == "Not enough permissions"
