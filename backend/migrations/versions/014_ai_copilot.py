"""AI copilot: the audit trail of copilot AI attempts and per-workspace daily limits.

Revision ID: 010
Revises: 009
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = "014"
down_revision = "013"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "copilot_calls",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("feature", sa.String(length=40), nullable=False),
        sa.Column("subject_type", sa.String(length=20), nullable=False),
        sa.Column("subject_id", UUID, nullable=True),
        sa.Column("channel", sa.String(length=20), nullable=True),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("redactions", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("prompt_characters", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_characters", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_copilot_calls_tenant_id", "copilot_calls", ["tenant_id"])
    op.create_index("ix_copilot_calls_user_id", "copilot_calls", ["user_id"])
    op.create_index("ix_copilot_calls_status", "copilot_calls", ["status"])
    op.create_index("ix_copilot_calls_created_at", "copilot_calls", ["created_at"])
    op.create_index("idx_copilot_calls_tenant_created", "copilot_calls", ["tenant_id", "created_at"])

    op.create_table(
        "copilot_tenant_limits",
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), primary_key=True, nullable=False),
        sa.Column("daily_limit", sa.Integer(), nullable=False),
        sa.Column("updated_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("copilot_tenant_limits")
    op.drop_index("idx_copilot_calls_tenant_created", table_name="copilot_calls")
    op.drop_index("ix_copilot_calls_created_at", table_name="copilot_calls")
    op.drop_index("ix_copilot_calls_status", table_name="copilot_calls")
    op.drop_index("ix_copilot_calls_user_id", table_name="copilot_calls")
    op.drop_index("ix_copilot_calls_tenant_id", table_name="copilot_calls")
    op.drop_table("copilot_calls")
