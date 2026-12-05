"""Feature flags as they apply to the caller's workspace. Read-only for tenants: platform admins set them."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import User
from app.schemas.platform import EffectiveFlagsResponse
from app.security.security import get_current_user
from app.services.feature_flags import effective_flags

router = APIRouter(prefix="/features", tags=["Feature Flags"])


@router.get("", response_model=EffectiveFlagsResponse)
async def get_feature_flags(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Every flag's effective value for the caller's workspace."""
    return EffectiveFlagsResponse(flags=await effective_flags(db, current_user.tenant_id))
