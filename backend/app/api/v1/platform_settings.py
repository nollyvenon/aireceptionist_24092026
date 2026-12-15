"""Platform settings for a platform administrator: the Google sign-in client ID and secret.

Only super_admin reaches these routes. The secret is write-only: it is never returned, only whether it is set.
"""

import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.models import RoleEnum, User
from app.security.audit import record_audit
from app.security.security import get_current_tenant_id, require_role
from app.services import google_oauth, platform_flags

router = APIRouter(prefix="/admin/platform", tags=["Platform administration"])

CLIENT_ID_PATTERN = re.compile(r"^[0-9A-Za-z._-]+\.apps\.googleusercontent\.com$")


class AIDraftsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


class AIDraftsStatus(BaseModel):
    enabled: bool
    source: str  # "admin_panel" once an administrator has saved a choice, otherwise "environment_default"


@router.get("/ai-drafts", response_model=AIDraftsStatus)
async def read_ai_drafts(
    current_user: User = Depends(require_role(RoleEnum.SUPER_ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    """Whether AI campaign drafting is switched on platform-wide, and where that choice comes from."""
    try:
        stored = await platform_flags.ai_drafts_stored(db)
    except platform_flags.PlatformFlagError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    if stored is None:
        return AIDraftsStatus(enabled=settings.AI_FEATURES_ENABLED, source="environment_default")
    return AIDraftsStatus(enabled=stored, source="admin_panel")


@router.put("/ai-drafts", response_model=AIDraftsStatus)
async def update_ai_drafts(
    data: AIDraftsUpdate,
    request: Request,
    current_user: User = Depends(require_role(RoleEnum.SUPER_ADMIN)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Switch AI campaign drafting on or off for every workspace. The choice is audited."""
    await platform_flags.save_ai_drafts(db, data.enabled, updated_by=current_user.id)
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="platform.ai_drafts.update",
        resource_type="platform_setting",
        resource_id=platform_flags.AI_DRAFTS_KEY,
        changes={"enabled": data.enabled},
    )
    await db.commit()
    return AIDraftsStatus(enabled=data.enabled, source="admin_panel")


class GoogleOAuthUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: str = Field(min_length=10, max_length=255)
    client_secret: str = Field(min_length=8, max_length=255)


class GoogleOAuthStatus(BaseModel):
    configured: bool
    client_id: str | None
    client_secret_set: bool


def _status(config: google_oauth.GoogleConfig | None) -> GoogleOAuthStatus:
    if config is None:
        return GoogleOAuthStatus(configured=False, client_id=None, client_secret_set=False)
    return GoogleOAuthStatus(configured=True, client_id=config.client_id, client_secret_set=True)


@router.get("/google-oauth", response_model=GoogleOAuthStatus)
async def read_google_oauth(
    current_user: User = Depends(require_role(RoleEnum.SUPER_ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    """Whether Google sign-in is set up, and the client ID that is configured."""
    try:
        config = await google_oauth.load_config(db)
    except google_oauth.GoogleOAuthNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    return _status(config)


@router.put("/google-oauth", response_model=GoogleOAuthStatus)
async def update_google_oauth(
    data: GoogleOAuthUpdate,
    request: Request,
    current_user: User = Depends(require_role(RoleEnum.SUPER_ADMIN)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Save the Google client ID and secret. Both are required together, so a half-entered pair is refused."""
    client_id = data.client_id.strip()
    client_secret = data.client_secret.strip()
    if not CLIENT_ID_PATTERN.match(client_id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The client ID must end with .apps.googleusercontent.com, as Google issues it.",
        )
    if any(ch.isspace() for ch in client_secret):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The client secret must not contain spaces.",
        )
    await google_oauth.save_config(db, client_id, client_secret, updated_by=current_user.id)
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="platform.google_oauth.update",
        resource_type="platform_setting",
        resource_id=google_oauth.SETTING_KEY,
        changes={"client_id_set": True, "client_secret_changed": True},
    )
    await db.commit()
    return _status(google_oauth.GoogleConfig(client_id=client_id, client_secret=client_secret))
