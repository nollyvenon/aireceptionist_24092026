"""Feature gate for modules that ship disabled by default.

When CRM_MODULE_ENABLED is false, the gated routes answer 404 as though they did not exist.
"""

from fastapi import HTTPException, status

from app.config import settings


def require_crm_module() -> None:
    if not settings.CRM_MODULE_ENABLED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
