"""Each module gate answers 404 while its flag is off, and lets a request through while the flag is on.

The integrations gate is also exercised through its routes. The CRM and messaging gates are shared modules, so
their flags are checked here directly.
"""

import pytest
from fastapi import HTTPException

from app.config import settings
from app.security.feature_gate import (
    require_crm_module,
    require_integrations_module,
    require_messaging_module,
)

GATES = [
    (require_crm_module, "CRM_MODULE_ENABLED"),
    (require_messaging_module, "MESSAGING_MODULE_ENABLED"),
    (require_integrations_module, "INTEGRATIONS_MODULE_ENABLED"),
]


@pytest.mark.parametrize(("gate", "flag"), GATES)
def test_a_gate_answers_404_while_its_flag_is_off(gate, flag, monkeypatch) -> None:
    monkeypatch.setattr(settings, flag, False)

    with pytest.raises(HTTPException) as refused:
        gate()

    assert refused.value.status_code == 404


@pytest.mark.parametrize(("gate", "flag"), GATES)
def test_a_gate_lets_a_request_through_while_its_flag_is_on(
    gate, flag, monkeypatch
) -> None:
    monkeypatch.setattr(settings, flag, True)

    assert gate() is None
