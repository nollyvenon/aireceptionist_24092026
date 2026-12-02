"""Voice receptionist pipeline: consent history, background jobs, call idempotency.

- contact_consents: append-only consent history per contact and channel.
- background_jobs: durable queue with leases, retries and dead-lettering.
- calls: one record per provider call in a workspace (partial unique index on call_sid).
- appointments: start_time and end_time become nullable so a caller can request an
  appointment before staff confirm a time.

Downgrade restores NOT NULL on the appointment times. It fails while appointment requests
without a time still exist; those rows must be scheduled or removed first.

Revision ID: 004
Revises: 003
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("appointments", "start_time", existing_type=sa.DateTime(), nullable=True)
    op.alter_column("appointments", "end_time", existing_type=sa.DateTime(), nullable=True)

    op.create_index(
        "uq_calls_tenant_call_sid",
        "calls",
        ["tenant_id", "call_sid"],
        unique=True,
        postgresql_where=sa.text("call_sid IS NOT NULL"),
    )

    op.create_table(
        "contact_consents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("contacts.id"), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("source", sa.String(length=100), nullable=False),
        sa.Column("evidence", sa.String(length=500), nullable=True),
        sa.Column("recorded_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("recorded_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_contact_consents_tenant_id", "contact_consents", ["tenant_id"])
    op.create_index(
        "ix_contact_consents_contact_channel",
        "contact_consents",
        ["contact_id", "channel", "recorded_at"],
    )

    op.create_table(
        "background_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("kind", sa.String(length=100), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("run_after", sa.DateTime(), nullable=False),
        sa.Column("locked_by", sa.String(length=100), nullable=True),
        sa.Column("locked_until", sa.DateTime(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("idempotency_key", name="background_jobs_idempotency_key_key"),
    )
    op.create_index("ix_background_jobs_tenant_id", "background_jobs", ["tenant_id"])
    op.create_index("ix_background_jobs_kind", "background_jobs", ["kind"])
    op.create_index("ix_background_jobs_due", "background_jobs", ["status", "run_after"])


def downgrade() -> None:
    op.drop_index("ix_background_jobs_due", table_name="background_jobs")
    op.drop_index("ix_background_jobs_kind", table_name="background_jobs")
    op.drop_index("ix_background_jobs_tenant_id", table_name="background_jobs")
    op.drop_table("background_jobs")

    op.drop_index("ix_contact_consents_contact_channel", table_name="contact_consents")
    op.drop_index("ix_contact_consents_tenant_id", table_name="contact_consents")
    op.drop_table("contact_consents")

    op.drop_index("uq_calls_tenant_call_sid", table_name="calls")

    op.alter_column("appointments", "end_time", existing_type=sa.DateTime(), nullable=False)
    op.alter_column("appointments", "start_time", existing_type=sa.DateTime(), nullable=False)
