"""Platform admin console: tenant suspension, plan catalogue, feature flags, platform audit, system logs, backup runs.

Revision ID: 010
Revises: 009
"""

import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)

# The catalogue starts with the four codes the application already uses (PlanEnum). Tenants keep their existing plan codes.
SEED_PLANS = [
    {"code": "starter", "name": "Starter", "monthly_price_cents": 4900, "calls_per_month": 500, "sms_per_month": 200, "max_seats": 3, "sort_order": 1},
    {"code": "professional", "name": "Professional", "monthly_price_cents": 19900, "calls_per_month": 2500, "sms_per_month": 1000, "max_seats": 10, "sort_order": 2},
    {"code": "business", "name": "Business", "monthly_price_cents": 49900, "calls_per_month": 10000, "sms_per_month": 5000, "max_seats": 50, "sort_order": 3},
    {"code": "enterprise", "name": "Enterprise", "monthly_price_cents": None, "calls_per_month": 50000, "sms_per_month": 25000, "max_seats": 500, "sort_order": 4},
]


def upgrade() -> None:
    op.add_column("tenants", sa.Column("suspended_at", sa.DateTime(), nullable=True))
    op.add_column("tenants", sa.Column("suspension_reason", sa.String(length=500), nullable=True))

    plans = op.create_table(
        "plans",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("monthly_price_cents", sa.Integer(), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="USD"),
        sa.Column("calls_per_month", sa.Integer(), nullable=False),
        sa.Column("sms_per_month", sa.Integer(), nullable=False),
        sa.Column("max_seats", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_plans_code", "plans", ["code"], unique=True)
    op.create_index("ix_plans_is_active", "plans", ["is_active"])

    op.bulk_insert(
        plans,
        [
            {
                "id": uuid.uuid4(),
                "currency": "USD",
                "is_active": True,
                "created_at": datetime(2026, 1, 1),
                "updated_at": datetime(2026, 1, 1),
                **plan,
            }
            for plan in SEED_PLANS
        ],
    )

    op.create_table(
        "feature_flags",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_feature_flags_key", "feature_flags", ["key"], unique=True)

    op.create_table(
        "feature_flag_overrides",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("flag_id", UUID, sa.ForeignKey("feature_flags.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("flag_id", "tenant_id", name="uq_feature_flag_override"),
    )
    op.create_index("ix_feature_flag_overrides_flag_id", "feature_flag_overrides", ["flag_id"])
    op.create_index("ix_feature_flag_overrides_tenant_id", "feature_flag_overrides", ["tenant_id"])

    op.create_table(
        "platform_audit_logs",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("target_type", sa.String(length=50), nullable=False),
        sa.Column("target_id", sa.String(length=255), nullable=False),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True),
        sa.Column("changes", postgresql.JSONB(), nullable=False),
        sa.Column("ip_address", sa.String(length=50), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_platform_audit_logs_actor_user_id", "platform_audit_logs", ["actor_user_id"])
    op.create_index("ix_platform_audit_logs_action", "platform_audit_logs", ["action"])
    op.create_index("ix_platform_audit_logs_tenant_id", "platform_audit_logs", ["tenant_id"])
    op.create_index("ix_platform_audit_logs_created_at", "platform_audit_logs", ["created_at"])

    op.create_table(
        "system_logs",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("level", sa.String(length=10), nullable=False),
        sa.Column("component", sa.String(length=50), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_system_logs_level", "system_logs", ["level"])
    op.create_index("ix_system_logs_component", "system_logs", ["component"])
    op.create_index("ix_system_logs_tenant_id", "system_logs", ["tenant_id"])
    op.create_index("ix_system_logs_created_at", "system_logs", ["created_at"])

    op.create_table(
        "backup_runs",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("location", sa.String(length=500), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_backup_runs_kind", "backup_runs", ["kind"])
    op.create_index("ix_backup_runs_status", "backup_runs", ["status"])
    op.create_index("ix_backup_runs_started_at", "backup_runs", ["started_at"])
    op.create_index("ix_backup_runs_created_at", "backup_runs", ["created_at"])


def downgrade() -> None:
    op.drop_table("backup_runs")
    op.drop_table("system_logs")
    op.drop_table("platform_audit_logs")
    op.drop_table("feature_flag_overrides")
    op.drop_table("feature_flags")
    op.drop_table("plans")
    op.drop_column("tenants", "suspension_reason")
    op.drop_column("tenants", "suspended_at")
