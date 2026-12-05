"""Third-party integrations: provider connections, CRM external refs, outbound webhooks and deliveries.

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
    op.create_table(
        "integration_connections",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("encrypted_secrets", sa.Text(), nullable=False),
        sa.Column("external_account", sa.String(length=255), nullable=True),
        sa.Column("token_expires_at", sa.DateTime(), nullable=True),
        sa.Column(
            "settings", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column(
            "connected_by_user_id",
            UUID,
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "tenant_id", "provider", name="uq_integration_connections_tenant_provider"
        ),
    )
    op.create_index(
        "ix_integration_connections_tenant_id", "integration_connections", ["tenant_id"]
    )

    op.create_table(
        "integration_external_refs",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("local_id", UUID, nullable=False),
        sa.Column("remote_id", sa.String(length=255), nullable=False),
        sa.Column("synced_at", sa.DateTime(), nullable=False),
        sa.Column("remote_modified_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint(
            "tenant_id",
            "provider",
            "entity_type",
            "local_id",
            name="uq_integration_external_refs_local",
        ),
    )
    op.create_index(
        "ix_integration_external_refs_tenant_id",
        "integration_external_refs",
        ["tenant_id"],
    )
    op.create_index(
        "ix_integration_external_refs_remote",
        "integration_external_refs",
        ["tenant_id", "provider", "entity_type", "remote_id"],
    )

    op.create_table(
        "outbound_webhook_endpoints",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("url_host", sa.String(length=255), nullable=False),
        sa.Column("encrypted_secrets", sa.Text(), nullable=False),
        sa.Column("events", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_by_user_id",
            UUID,
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_outbound_webhook_endpoints_tenant_id",
        "outbound_webhook_endpoints",
        ["tenant_id"],
    )
    op.create_index(
        "ix_outbound_webhook_endpoints_tenant_active",
        "outbound_webhook_endpoints",
        ["tenant_id", "is_active"],
    )

    op.create_table(
        "integration_deliveries",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("destination_kind", sa.String(length=20), nullable=False),
        sa.Column("destination_id", sa.String(length=64), nullable=False),
        sa.Column("event_id", UUID, nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("payload", JSONB, nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "attempts", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column("response_status", sa.Integer(), nullable=True),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column(
            "idempotency_key", sa.String(length=255), nullable=False, unique=True
        ),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("delivered_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_integration_deliveries_tenant_id", "integration_deliveries", ["tenant_id"]
    )
    op.create_index(
        "ix_integration_deliveries_created_at", "integration_deliveries", ["created_at"]
    )
    op.create_index(
        "ix_integration_deliveries_destination",
        "integration_deliveries",
        ["tenant_id", "destination_kind", "destination_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_integration_deliveries_destination", table_name="integration_deliveries"
    )
    op.drop_index(
        "ix_integration_deliveries_created_at", table_name="integration_deliveries"
    )
    op.drop_index(
        "ix_integration_deliveries_tenant_id", table_name="integration_deliveries"
    )
    op.drop_table("integration_deliveries")

    op.drop_index(
        "ix_outbound_webhook_endpoints_tenant_active",
        table_name="outbound_webhook_endpoints",
    )
    op.drop_index(
        "ix_outbound_webhook_endpoints_tenant_id",
        table_name="outbound_webhook_endpoints",
    )
    op.drop_table("outbound_webhook_endpoints")

    op.drop_index(
        "ix_integration_external_refs_remote", table_name="integration_external_refs"
    )
    op.drop_index(
        "ix_integration_external_refs_tenant_id", table_name="integration_external_refs"
    )
    op.drop_table("integration_external_refs")

    op.drop_index(
        "ix_integration_connections_tenant_id", table_name="integration_connections"
    )
    op.drop_table("integration_connections")
