"""Messaging routes for SMS, WhatsApp, Email, and other channels"""

from datetime import datetime
from typing import Callable, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from database import get_db
from app.models.customer import Customer
from app.models.message import Campaign, CampaignStatus, Message, MessageChannel, MessageStatus, MessageTemplate
from app.schemas.message import (
    CampaignCreate,
    CampaignResponse,
    MessageCreate,
    MessageResponse,
    TemplateCreate,
    TemplateResponse,
    TemplateUpdate,
)
from app.services.email_service import EmailService
from app.services.provider_errors import ProviderNotConfiguredError, ProviderSendError
from app.services.sms_service import SMSService
from app.middleware.auth import get_current_user
from app.models.user import User

router = APIRouter(prefix="/api/v1/messaging", tags=["messaging"])
sms_service = SMSService()
email_service = EmailService()


def _parse_channel(value: str) -> MessageChannel:
    try:
        return MessageChannel(value)
    except ValueError as exc:
        allowed = ", ".join(c.value for c in MessageChannel)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unknown channel '{value}'. Allowed: {allowed}",
        ) from exc


def _require_customer(db: Session, org_id: UUID, customer_id: Optional[UUID]) -> None:
    if customer_id is None:
        return
    exists = db.query(Customer.id).filter(
        Customer.id == customer_id, Customer.organization_id == org_id
    ).first()
    if exists is None:
        raise HTTPException(status_code=404, detail="Customer not found")


def _record_and_send(
    db: Session,
    user: User,
    data: MessageCreate,
    channel: MessageChannel,
    send: Callable[[], Optional[str]],
) -> dict:
    """Persist the outbound message, hand it to the provider, and record the outcome.

    Provider failures are recorded on the message row and surfaced to the caller
    (503 when the provider is not configured, 502 when it rejects the message).
    """
    org_id = user.organization_id
    _require_customer(db, org_id, data.customer_id)
    if data.campaign_id is not None:
        campaign = db.query(Campaign.id).filter(
            Campaign.id == data.campaign_id, Campaign.organization_id == org_id
        ).first()
        if campaign is None:
            raise HTTPException(status_code=404, detail="Campaign not found")

    message = Message(
        organization_id=org_id,
        customer_id=data.customer_id,
        campaign_id=data.campaign_id,
        channel=channel,
        recipient=data.recipient,
        subject=data.subject,
        body=data.body,
        extra_data=data.extra_data,
        status=MessageStatus.PENDING,
    )
    db.add(message)
    db.flush()

    try:
        external_id = send()
    except ProviderNotConfiguredError as exc:
        message.status = MessageStatus.FAILED
        message.bounce_reason = str(exc)
        db.commit()
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ProviderSendError as exc:
        message.status = MessageStatus.FAILED
        message.bounce_reason = str(exc)
        db.commit()
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    message.status = MessageStatus.SENT
    message.external_message_id = external_id or None
    db.commit()
    db.refresh(message)
    return {
        "status": "sent",
        "message_id": str(message.id),
        "external_message_id": message.external_message_id,
    }


# Send SMS
@router.post("/sms/send")
def send_sms(
    message_data: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Send an SMS through Twilio and record it"""
    return _record_and_send(
        db, current_user, message_data, MessageChannel.SMS,
        lambda: sms_service.send_sms(message_data.recipient, message_data.body),
    )


# Send WhatsApp
@router.post("/whatsapp/send")
def send_whatsapp(
    message_data: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Send a WhatsApp message through Twilio and record it"""
    return _record_and_send(
        db, current_user, message_data, MessageChannel.WHATSAPP,
        lambda: sms_service.send_whatsapp(message_data.recipient, message_data.body),
    )


# Send Email
@router.post("/email/send")
def send_email(
    message_data: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Send an email through SendGrid and record it"""
    if not message_data.subject:
        raise HTTPException(status_code=422, detail="subject is required for email")
    return _record_and_send(
        db, current_user, message_data, MessageChannel.EMAIL,
        lambda: email_service.send_email(
            message_data.recipient, message_data.subject, message_data.body
        ),
    )


# Create campaign
@router.post("/campaigns", response_model=CampaignResponse, status_code=status.HTTP_201_CREATED)
def create_campaign(
    campaign_data: CampaignCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a messaging campaign in draft status"""
    org_id = current_user.organization_id
    channel = _parse_channel(campaign_data.channel)
    if campaign_data.template_id is not None:
        template = db.query(MessageTemplate.id).filter(
            MessageTemplate.id == campaign_data.template_id,
            MessageTemplate.organization_id == org_id,
            MessageTemplate.is_active.is_(True),
        ).first()
        if template is None:
            raise HTTPException(status_code=404, detail="Template not found")

    campaign = Campaign(
        organization_id=org_id,
        template_id=campaign_data.template_id,
        name=campaign_data.name,
        description=campaign_data.description,
        channel=channel,
        target_segment=campaign_data.target_segment,
        target_count=campaign_data.target_count,
        scheduled_at=campaign_data.scheduled_at,
        status=CampaignStatus.DRAFT,
    )
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    return campaign


# List campaigns
@router.get("/campaigns", response_model=List[CampaignResponse])
def list_campaigns(
    skip: int = 0,
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List the organization's campaigns"""
    return db.query(Campaign).filter(
        Campaign.organization_id == current_user.organization_id
    ).order_by(Campaign.created_at.desc()).offset(skip).limit(limit).all()


def _get_template(db: Session, user: User, template_id: UUID) -> MessageTemplate:
    template = db.query(MessageTemplate).filter(
        MessageTemplate.id == template_id,
        MessageTemplate.organization_id == user.organization_id,
        MessageTemplate.is_active.is_(True),
    ).first()
    if template is None:
        raise HTTPException(status_code=404, detail="Template not found")
    return template


# Create message template
@router.post("/templates", response_model=TemplateResponse, status_code=status.HTTP_201_CREATED)
def create_template(
    template_data: TemplateCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a message template"""
    template = MessageTemplate(
        organization_id=current_user.organization_id,
        name=template_data.name,
        channel=_parse_channel(template_data.channel),
        description=template_data.description,
        subject=template_data.subject,
        body=template_data.body,
        variables=template_data.variables,
    )
    db.add(template)
    db.commit()
    db.refresh(template)
    return template


# List templates
@router.get("/templates", response_model=List[TemplateResponse])
def list_templates(
    channel: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List active message templates"""
    query = db.query(MessageTemplate).filter(
        MessageTemplate.organization_id == current_user.organization_id,
        MessageTemplate.is_active.is_(True),
    )
    if channel:
        query = query.filter(MessageTemplate.channel == _parse_channel(channel))
    return query.order_by(MessageTemplate.created_at.desc()).all()


# Get a message template
@router.get("/templates/{template_id}", response_model=TemplateResponse)
def get_template(
    template_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get one active message template"""
    return _get_template(db, current_user, template_id)


# Update a message template
@router.put("/templates/{template_id}", response_model=TemplateResponse)
def update_template(
    template_id: UUID,
    template_data: TemplateUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update fields of an active message template"""
    template = _get_template(db, current_user, template_id)
    for field, value in template_data.model_dump(exclude_unset=True).items():
        setattr(template, field, value)
    db.commit()
    db.refresh(template)
    return template


# Delete (deactivate) a message template
@router.delete("/templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_template(
    template_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Deactivate a message template. Campaigns and history keep their reference."""
    template = _get_template(db, current_user, template_id)
    template.is_active = False
    template.updated_at = datetime.utcnow()
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# Get message history
@router.get("/history/{customer_id}", response_model=List[MessageResponse])
def get_message_history(
    customer_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get customer message history"""
    return db.query(Message).filter(
        Message.customer_id == customer_id,
        Message.organization_id == current_user.organization_id,
    ).order_by(Message.created_at.desc()).limit(100).all()


# Drip campaign
@router.post("/drips", response_model=dict)
async def create_drip_campaign(
    drip_data: dict,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create drip email/SMS sequence"""
    try:
        drip = await sms_service.create_drip_sequence(
            organization_id=current_user.organization_id,
            name=drip_data.get("name"),
            steps=drip_data.get("steps"),
            trigger=drip_data.get("trigger"),
            db=db,
        )
        return drip
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# Broadcast campaign
@router.post("/broadcast", response_model=dict)
async def send_broadcast(
    broadcast_data: dict,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Send broadcast message to segment"""
    try:
        result = await sms_service.send_broadcast(
            organization_id=current_user.organization_id,
            segment=broadcast_data.get("segment"),
            channel=broadcast_data.get("channel"),
            message=broadcast_data.get("message"),
            db=db,
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# Conversation inbox
@router.get("/inbox", response_model=List[MessageResponse])
def get_inbox(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get conversation inbox"""
    return db.query(Message).filter(
        Message.organization_id == current_user.organization_id,
        Message.direction == "inbound",
    ).order_by(Message.created_at.desc()).limit(50).all()
