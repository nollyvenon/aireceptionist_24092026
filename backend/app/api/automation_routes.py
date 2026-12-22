"""Automation/Workflow routes"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from uuid import UUID
from database import get_db
from app.models.automation import Automation, AutomationTrigger
from app.schemas.automation import AutomationCreate, AutomationUpdate
from app.services.automation_service import AutomationService
from app.middleware.auth import get_current_user

router = APIRouter(prefix="/api/v1/automations", tags=["automations"])
automation_service = AutomationService()


def _automation_view(automation: Automation) -> dict:
    return {
        "id": str(automation.id),
        "organization_id": str(automation.organization_id),
        "name": automation.name,
        "description": automation.description,
        "trigger_type": automation.trigger.value if hasattr(automation.trigger, "value") else str(automation.trigger),
        "trigger_config": automation.trigger_conditions or {},
        "actions": automation.actions or [],
        "is_active": automation.is_active,
        "execution_count": int(automation.execution_count or 0),
        "success_count": int(automation.success_count or 0),
        "failure_count": int(automation.failure_count or 0),
        "last_executed_at": automation.last_executed_at.isoformat() if automation.last_executed_at else None,
        "created_at": automation.created_at.isoformat() if automation.created_at else None,
        "updated_at": automation.updated_at.isoformat() if automation.updated_at else None,
    }


def _parse_trigger(value: str) -> AutomationTrigger:
    try:
        return AutomationTrigger(value)
    except ValueError as exc:
        allowed = ", ".join(t.value for t in AutomationTrigger)
        raise HTTPException(
            status_code=422,
            detail=f"Unknown trigger_type '{value}'. Allowed: {allowed}",
        ) from exc


# Create automation workflow
@router.post("/", response_model=dict)
async def create_automation(
    automation_data: AutomationCreate,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create automation workflow"""
    automation = Automation(
        organization_id=current_user.organization_id,
        name=automation_data.name,
        description=automation_data.description,
        trigger=_parse_trigger(automation_data.trigger_type),
        trigger_conditions=automation_data.trigger_config,
        actions=[action.model_dump() for action in automation_data.actions],
        is_active=automation_data.is_active,
    )
    db.add(automation)
    db.commit()
    db.refresh(automation)
    return _automation_view(automation)

# List automations
@router.get("/")
async def list_automations(
    skip: int = 0,
    limit: int = 50,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List all automations"""
    rows = db.query(Automation).filter(
        Automation.organization_id == current_user.organization_id
    ).offset(skip).limit(limit).all()
    return [_automation_view(a) for a in rows]

# Get automation
@router.get("/{automation_id}")
async def get_automation(
    automation_id: UUID,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get automation details"""
    automation = db.query(Automation).filter(
        Automation.id == automation_id,
        Automation.organization_id == current_user.organization_id
    ).first()
    if not automation:
        raise HTTPException(status_code=404, detail="Automation not found")
    return _automation_view(automation)

# Update automation
@router.put("/{automation_id}")
async def update_automation(
    automation_id: UUID,
    automation_data: AutomationUpdate,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update automation"""
    automation = db.query(Automation).filter(
        Automation.id == automation_id,
        Automation.organization_id == current_user.organization_id
    ).first()
    if not automation:
        raise HTTPException(status_code=404, detail="Automation not found")

    if automation_data.name is not None:
        automation.name = automation_data.name
    if automation_data.description is not None:
        automation.description = automation_data.description
    if automation_data.trigger_type is not None:
        automation.trigger = _parse_trigger(automation_data.trigger_type)
    if automation_data.trigger_config is not None:
        automation.trigger_conditions = automation_data.trigger_config
    if automation_data.actions is not None:
        automation.actions = [action.model_dump() for action in automation_data.actions]
    if automation_data.is_active is not None:
        automation.is_active = automation_data.is_active
    db.commit()
    db.refresh(automation)
    return _automation_view(automation)

# Delete automation
@router.delete("/{automation_id}")
async def delete_automation(
    automation_id: UUID,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete automation"""
    automation = db.query(Automation).filter(
        Automation.id == automation_id,
        Automation.organization_id == current_user.organization_id
    ).first()
    if not automation:
        raise HTTPException(status_code=404, detail="Automation not found")

    db.delete(automation)
    db.commit()
    return {"status": "deleted"}

# Toggle automation
@router.post("/{automation_id}/toggle")
async def toggle_automation(
    automation_id: UUID,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Enable/disable automation"""
    automation = db.query(Automation).filter(
        Automation.id == automation_id,
        Automation.organization_id == current_user.organization_id
    ).first()
    if not automation:
        raise HTTPException(status_code=404, detail="Automation not found")

    automation.is_active = not automation.is_active
    db.commit()
    db.refresh(automation)
    return {"is_active": automation.is_active}

# Trigger automation manually
@router.post("/{automation_id}/trigger")
async def trigger_automation_manual(
    automation_id: UUID,
    trigger_data: dict,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Manually trigger automation"""
    try:
        automation = db.query(Automation).filter(
            Automation.id == automation_id,
            Automation.organization_id == current_user.organization_id
        ).first()
        if not automation:
            raise HTTPException(status_code=404, detail="Automation not found")

        result = await automation_service.execute_automation(
            automation=automation,
            trigger_data=trigger_data,
            db=db
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# Automation templates
@router.get("/templates/list")
async def get_automation_templates():
    """Get automation templates"""
    return [
        {
            "name": "Send reminder before appointment",
            "trigger": "appointment_24h_before",
            "actions": ["send_sms", "send_email"]
        },
        {
            "name": "Follow-up after appointment",
            "trigger": "appointment_completed",
            "actions": ["send_email", "request_review"]
        },
        {
            "name": "Upsell after payment",
            "trigger": "payment_received",
            "actions": ["send_email", "update_crm"]
        },
        {
            "name": "Cancel reminder for no-show",
            "trigger": "no_show",
            "actions": ["send_sms", "cancel_recurring"]
        }
    ]

# Test automation
@router.post("/{automation_id}/test")
async def test_automation(
    automation_id: UUID,
    test_data: dict,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Test automation with sample data"""
    try:
        automation = db.query(Automation).filter(
            Automation.id == automation_id,
            Automation.organization_id == current_user.organization_id
        ).first()
        if not automation:
            raise HTTPException(status_code=404, detail="Automation not found")

        result = await automation_service.test_automation(
            automation=automation,
            test_data=test_data
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
