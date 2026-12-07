"""Feature gates for modules that ship disabled by default.

When a module's flag is false, its gated routes answer 404 as though they did not exist.
"""

from fastapi import HTTPException, status

from app.config import settings


def require_crm_module() -> None:
    if not settings.CRM_MODULE_ENABLED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


def require_messaging_module() -> None:
    if not settings.MESSAGING_MODULE_ENABLED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


def require_integrations_module() -> None:
    if not settings.INTEGRATIONS_MODULE_ENABLED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


def require_automations_module() -> None:
    if not settings.AUTOMATIONS_MODULE_ENABLED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


def require_copilot_module() -> None:
    if not settings.COPILOT_MODULE_ENABLED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
