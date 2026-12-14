from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, status, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func
from twilio.base.exceptions import TwilioException
from uuid import UUID

from app.database import get_db
from app.models.models import Call, Contact, PhoneNumber, Tenant, User
from app.schemas.schemas import CallResponse, CallListResponse, CallUpdate
from app.schemas.voice import OutboundCallCreate
from app.security.audit import record_audit
from app.security.permissions import WRITE_ROLES
from app.security.security import get_current_user, get_current_tenant_id, require_role
from app.services.call_lifecycle import (
    CallNotLiveError,
    OutboundRefusedError,
    ProviderRejectedCallError,
    PublicUrlNotConfiguredError,
    RecordingStateError,
    set_call_recording,
    start_outbound_call,
    transfer_live_call,
)
from app.services.clock import utc_now
from app.services.phone import normalize_e164
from app.services.provider_errors import ProviderNotConfiguredError
from app.services.twilio_service import download_recording_audio
from app.services.workspace_clients import twilio_credentials

router = APIRouter(prefix="/calls", tags=["Calls"])


@router.get("", response_model=CallListResponse)
async def list_calls(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str = Query(None),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """List calls for current tenant"""
    filters = [Call.tenant_id == tenant_id]

    if status:
        filters.append(Call.status == status)

    # Count and page use the same filters, so the total describes the filtered result set
    count_result = await db.execute(select(func.count(Call.id)).where(*filters))
    total = count_result.scalar() or 0

    # Pagination
    query = select(Call).where(*filters).order_by(desc(Call.started_at))
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    calls = result.scalars().all()

    return CallListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=[CallResponse.model_validate(call) for call in calls]
    )


@router.get("/{call_id}", response_model=CallResponse)
async def get_call(
    call_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get call details"""
    result = await db.execute(
        select(Call).where(
            Call.id == call_id,
            Call.tenant_id == tenant_id
        )
    )
    call = result.scalar_one_or_none()

    if not call:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Call not found"
        )

    return CallResponse.model_validate(call)


@router.put("/{call_id}", response_model=CallResponse)
async def update_call(
    call_id: UUID,
    data: CallUpdate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Update call"""
    result = await db.execute(
        select(Call).where(
            Call.id == call_id,
            Call.tenant_id == tenant_id
        )
    )
    call = result.scalar_one_or_none()

    if not call:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Call not found"
        )

    # Update fields
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(call, field, value)

    await db.commit()
    await db.refresh(call)

    return CallResponse.model_validate(call)


async def _tenant_call(db: AsyncSession, call_id: UUID, tenant_id: UUID) -> Call:
    """The call if it belongs to this workspace. Other workspaces' calls look the same as missing ones."""
    result = await db.execute(select(Call).where(Call.id == call_id, Call.tenant_id == tenant_id))
    call = result.scalar_one_or_none()
    if call is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found")
    return call


def _twilio_not_connected() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Twilio is not connected for this workspace. Add it under Settings > Providers.",
    )


@router.post("/outbound", response_model=CallResponse, status_code=status.HTTP_201_CREATED)
async def start_outbound(
    request: Request,
    data: OutboundCallCreate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Place an outbound call. Refused without granted voice consent, outside business hours, or over capacity."""
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
    contact = (
        await db.execute(select(Contact).where(Contact.id == data.contact_id, Contact.tenant_id == tenant_id))
    ).scalar_one_or_none()
    if contact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")
    number = (
        await db.execute(
            select(PhoneNumber).where(
                PhoneNumber.id == data.phone_number_id,
                PhoneNumber.tenant_id == tenant_id,
                PhoneNumber.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if number is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Phone number not found")
    try:
        call = await start_outbound_call(
            db,
            tenant=tenant,
            phone_number=number,
            contact=contact,
            purpose=data.purpose,
            now=utc_now(),
        )
    except OutboundRefusedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ProviderRejectedCallError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except PublicUrlNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ProviderNotConfiguredError as exc:
        raise _twilio_not_connected() from exc
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="call.outbound.start",
        resource_type="call",
        resource_id=str(call.id),
        changes={"contact_id": str(contact.id), "purpose": data.purpose},
    )
    await db.commit()
    return CallResponse.model_validate(call)


@router.post("/{call_id}/transfer")
async def transfer_call(
    request: Request,
    call_id: UUID,
    to_number: str = Query(..., description="E.164 phone number to transfer the live call to"),
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Transfer a connected call to another number through the workspace's Twilio account."""
    call = await _tenant_call(db, call_id, tenant_id)
    destination = normalize_e164(to_number)
    if destination is None:
        raise HTTPException(status_code=422, detail="to_number must be a valid phone number")
    try:
        await transfer_live_call(db, call, destination)
    except CallNotLiveError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ProviderNotConfiguredError as exc:
        raise _twilio_not_connected() from exc
    except (TwilioException, OSError) as exc:  # the Twilio client uses requests, whose network errors are OSError
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The telephony provider rejected the transfer.",
        ) from exc
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="call.transfer",
        resource_type="call",
        resource_id=str(call.id),
        changes={"to_number": destination},
    )
    await db.commit()
    return {"status": "transferred", "call_id": str(call_id)}


class RecordingAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["start", "stop"]


@router.post("/{call_id}/record")
async def record_call(
    request: Request,
    call_id: UUID,
    data: RecordingAction,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Start or stop recording a connected call. The state is kept on the call and every change is audited."""
    call = await _tenant_call(db, call_id, tenant_id)
    resource_id = str(call.id)
    try:
        recording_status = await set_call_recording(db, call, data.action)
    except (CallNotLiveError, RecordingStateError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ProviderNotConfiguredError as exc:
        raise _twilio_not_connected() from exc
    except (TwilioException, OSError) as exc:  # the Twilio client uses requests, whose network errors are OSError
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The telephony provider rejected the recording change.",
        ) from exc
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action=f"call.recording.{data.action}",
        resource_type="call",
        resource_id=resource_id,
        changes={"recording_status": recording_status},
    )
    await db.commit()
    return {"call_id": resource_id, "recording_status": recording_status}


@router.get("/{call_id}/recording")
async def get_recording(
    request: Request,
    call_id: UUID,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Stream a call recording. The audio is fetched with the workspace's Twilio credentials, never a public link, and each access is audited."""
    call = await _tenant_call(db, call_id, tenant_id)
    if not call.recording_url:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No recording is available for this call")
    try:
        credentials = await twilio_credentials(db, tenant_id)
    except ProviderNotConfiguredError as exc:
        raise _twilio_not_connected() from exc
    try:
        audio = await download_recording_audio(call.recording_url, credentials.account_sid, credentials.auth_token)
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The recording could not be retrieved from the telephony provider.",
        ) from exc
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="call.recording.access",
        resource_type="call",
        resource_id=str(call.id),
        changes={},
    )
    await db.commit()
    return Response(content=audio, media_type="audio/mpeg", headers={"Cache-Control": "private, no-store"})


@router.get("/{call_id}/transcript")
async def get_transcript(
    call_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get call transcript"""
    result = await db.execute(
        select(Call).where(
            Call.id == call_id,
            Call.tenant_id == tenant_id
        )
    )
    call = result.scalar_one_or_none()

    if not call:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Call not found"
        )

    return {
        "transcript": call.transcript,
        "summary": call.summary,
        "sentiment": call.sentiment,
        "confidence": call.transcript_confidence,
    }
