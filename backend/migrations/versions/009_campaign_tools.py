"""Campaign tools: UTM tracking, conversion goals and the message template library.

Revision ID: 009
Revises: 008
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.add_column("campaigns", sa.Column("target_url", sa.String(length=500), nullable=True))
    op.add_column("campaigns", sa.Column("utm_source", sa.String(length=100), nullable=True))
    op.add_column("campaigns", sa.Column("utm_medium", sa.String(length=100), nullable=True))
    op.add_column("campaigns", sa.Column("utm_campaign", sa.String(length=100), nullable=True))
    op.add_column("campaigns", sa.Column("utm_content", sa.String(length=100), nullable=True))
    op.add_column("campaigns", sa.Column("goal_type", sa.String(length=20), nullable=True))
    op.add_column("campaigns", sa.Column("goal_target", sa.Integer(), nullable=True))

    op.create_table(
        "message_templates",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.UniqueConstraint("tenant_id", "name", name="uq_message_templates_tenant_name"),
    )
    op.create_index("ix_message_templates_tenant_id", "message_templates", ["tenant_id"])
    op.create_index("ix_message_templates_created_at", "message_templates", ["created_at"])


def downgrade() -> None:
    op.drop_table("message_templates")
    op.drop_column("campaigns", "goal_target")
    op.drop_column("campaigns", "goal_type")
    op.drop_column("campaigns", "utm_content")
    op.drop_column("campaigns", "utm_campaign")
    op.drop_column("campaigns", "utm_medium")
    op.drop_column("campaigns", "utm_source")
    op.drop_column("campaigns", "target_url")
