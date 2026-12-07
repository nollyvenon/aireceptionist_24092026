"""Workflow automation: rule scheduling columns, the run log and in-app notifications.

The automations table already exists. It gains created_by and next_run_at. Its existing columns are
kept and reused as the rule definition. automation_runs records each rule firing with its step log.
user_notifications holds the messages a rule's notify step writes for staff.

Revision ID: 010
Revises: 009
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = "010"
down_revision = "009"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.add_column("automations", sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("automations", sa.Column("next_run_at", sa.DateTime(), nullable=True))
    op.create_index("ix_automations_tenant_trigger", "automations", ["tenant_id", "trigger"])
    op.create_index("ix_automations_due", "automations", ["is_active", "next_run_at"])

    op.create_table(
        "automation_runs",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("automation_id", UUID, sa.ForeignKey("automations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("automation_name", sa.String(length=255), nullable=False),
        sa.Column("trigger", sa.String(length=100), nullable=False),
        sa.Column("dedupe_key", sa.String(length=255), nullable=False, unique=True),
        sa.Column("subject_type", sa.String(length=20), nullable=True),
        sa.Column("subject_id", UUID, nullable=True),
        sa.Column("contact_id", UUID, sa.ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="queued"),
        sa.Column("reason", sa.String(length=255), nullable=True),
        sa.Column("context", JSONB, nullable=False, server_default="{}"),
        sa.Column("actions", JSONB, nullable=False, server_default="[]"),
        sa.Column("steps", JSONB, nullable=False, server_default="[]"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("manual_retries", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_automation_runs_tenant_id", "automation_runs", ["tenant_id"])
    op.create_index("ix_automation_runs_automation_id", "automation_runs", ["automation_id"])
    op.create_index("ix_automation_runs_trigger", "automation_runs", ["trigger"])
    op.create_index("ix_automation_runs_contact_id", "automation_runs", ["contact_id"])
    op.create_index("ix_automation_runs_status", "automation_runs", ["status"])
    op.create_index("ix_automation_runs_created_at", "automation_runs", ["created_at"])
    op.create_index("ix_automation_runs_tenant_created", "automation_runs", ["tenant_id", "created_at"])

    op.create_table(
        "user_notifications",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", UUID, sa.ForeignKey("automation_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("read_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_user_notifications_tenant_id", "user_notifications", ["tenant_id"])
    op.create_index("ix_user_notifications_user_id", "user_notifications", ["user_id"])
    op.create_index("ix_user_notifications_run_id", "user_notifications", ["run_id"])
    op.create_index("ix_user_notifications_created_at", "user_notifications", ["created_at"])
    op.create_index("ix_user_notifications_user_unread", "user_notifications", ["tenant_id", "user_id", "read_at"])


def downgrade() -> None:
    op.drop_index("ix_user_notifications_user_unread", table_name="user_notifications")
    op.drop_index("ix_user_notifications_created_at", table_name="user_notifications")
    op.drop_index("ix_user_notifications_run_id", table_name="user_notifications")
    op.drop_index("ix_user_notifications_user_id", table_name="user_notifications")
    op.drop_index("ix_user_notifications_tenant_id", table_name="user_notifications")
    op.drop_table("user_notifications")

    op.drop_index("ix_automation_runs_tenant_created", table_name="automation_runs")
    op.drop_index("ix_automation_runs_created_at", table_name="automation_runs")
    op.drop_index("ix_automation_runs_status", table_name="automation_runs")
    op.drop_index("ix_automation_runs_contact_id", table_name="automation_runs")
    op.drop_index("ix_automation_runs_trigger", table_name="automation_runs")
    op.drop_index("ix_automation_runs_automation_id", table_name="automation_runs")
    op.drop_index("ix_automation_runs_tenant_id", table_name="automation_runs")
    op.drop_table("automation_runs")

    op.drop_index("ix_automations_due", table_name="automations")
    op.drop_index("ix_automations_tenant_trigger", table_name="automations")
    op.drop_column("automations", "next_run_at")
    op.drop_column("automations", "created_by")
