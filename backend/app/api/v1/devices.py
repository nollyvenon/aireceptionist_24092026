"""Push device registration for the mobile app. A signed-in user registers their own devices, removes them, and
sends a test push to them. Devices are never listed across accounts."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import User
from app.schemas.devices import DeviceRegister, DeviceResponse, PushTestResponse
from app.security.security import get_current_user
from app.services.push import (
    PushNotConfiguredError,
    PushUnavailableError,
    push_to_user,
    register_device,
    remove_device,
)

router = APIRouter(prefix="/devices", tags=["Devices"])

PUSH_NOT_CONFIGURED_DETAIL = "Push notifications are not configured on this server."
PUSH_UNAVAILABLE_DETAIL = "The push service is unavailable. Try again shortly."


@router.post("", response_model=DeviceResponse, status_code=status.HTTP_201_CREATED)
async def register(
    body: DeviceRegister,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    device, created = await register_device(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        push_token=body.push_token,
        platform=body.platform,
    )
    payload = DeviceResponse(
        id=device.id,
        platform=device.platform,
        created_at=device.created_at,
        last_seen_at=device.last_seen_at,
    )
    await db.commit()
    if not created:
        response.status_code = status.HTTP_200_OK
    return payload


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unregister(
    device_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not await remove_device(db, user_id=current_user.id, device_id=device_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/test", response_model=PushTestResponse)
async def send_test_push(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        summary = await push_to_user(
            db,
            user_id=current_user.id,
            title="VoiceDesk AI",
            body="Push notifications are working on this device.",
            data={"type": "test"},
        )
    except PushNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=PUSH_NOT_CONFIGURED_DETAIL) from exc
    except PushUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=PUSH_UNAVAILABLE_DETAIL) from exc
    await db.commit()
    return PushTestResponse(delivered=summary.delivered, removed=summary.removed, failed=summary.failed)
