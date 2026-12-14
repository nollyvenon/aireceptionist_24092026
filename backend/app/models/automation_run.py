"""AutomationRun: the outcome of one automation executing for one trigger event."""

import uuid

from sqlalchemy import Column, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.database import Base


class AutomationRunStatusEnum:
    SUCCESS = "success"
    FAILED = "failed"


class AutomationRun(Base):
    """One execution of an automation. A failed run keeps its error text for the run history."""

    __tablename__ = "automation_runs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    automation_id = Column(
        UUID(as_uuid=True), ForeignKey("automations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    trigger = Column(String(100), nullable=False)
    entity_type = Column(String(50), nullable=False)
    entity_id = Column(UUID(as_uuid=True), nullable=False)
    status = Column(String(20), nullable=False)
    error = Column(Text, nullable=True)
    result = Column(JSONB, nullable=False, default=dict, server_default="{}")
    started_at = Column(DateTime, server_default=func.now(), nullable=False, index=True)
    finished_at = Column(DateTime, nullable=True)

    __table_args__ = (Index("idx_automation_run_tenant_automation", "tenant_id", "automation_id"),)
