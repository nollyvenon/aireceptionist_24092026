"""Shared check that a user's organization may act: not suspended and not deleted."""

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.user import User


def ensure_organization_active(db: Session, user: User) -> None:
    organization = db.query(Organization).filter(Organization.id == user.organization_id).first()
    if organization is None or organization.deleted_at is not None or organization.is_suspended:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Organization is suspended")
