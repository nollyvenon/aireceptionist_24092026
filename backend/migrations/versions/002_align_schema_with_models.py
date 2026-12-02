"""Align the database schema with the SQLAlchemy models.

Migration 001 was written before the models were corrected, so it:
- named three JSONB columns "metadata", a name SQLAlchemy reserves on declarative
  classes; the models use call_metadata, apt_metadata and doc_metadata;
- did not create the indexes the models declare with index=True;
- used unique constraints where the models declare unique indexes.

The column renames keep existing data. Each unique constraint is replaced by a
unique index that enforces the same rule, which is how the models declare it.

Revision ID: 002
Revises: 001
"""

from alembic import op

# revision identifiers
revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None

# (table, column, unique) for every index declared on a model and absent from 001.
# The index name follows the SQLAlchemy convention ix_<table>_<column>.
NEW_INDEXES = [
    ("ai_agents", "created_at", False),
    ("ai_agents", "id", False),
    ("ai_agents", "is_active", False),
    ("ai_agents", "name", False),
    ("ai_agents", "tenant_id", False),
    ("api_keys", "created_at", False),
    ("api_keys", "id", False),
    ("api_keys", "is_active", False),
    ("api_keys", "key", True),
    ("api_keys", "user_id", False),
    ("appointments", "contact_id", False),
    ("appointments", "created_at", False),
    ("appointments", "id", False),
    ("appointments", "start_time", False),
    ("appointments", "status", False),
    ("appointments", "tenant_id", False),
    ("audit_logs", "created_at", False),
    ("audit_logs", "id", False),
    ("audit_logs", "tenant_id", False),
    ("audit_logs", "user_id", False),
    ("automations", "created_at", False),
    ("automations", "id", False),
    ("automations", "is_active", False),
    ("automations", "tenant_id", False),
    ("calls", "ai_agent_id", False),
    ("calls", "call_sid", False),
    ("calls", "contact_id", False),
    ("calls", "created_at", False),
    ("calls", "id", False),
    ("calls", "phone_number_id", False),
    ("calls", "started_at", False),
    ("calls", "status", False),
    ("calls", "tenant_id", False),
    ("companies", "created_at", False),
    ("companies", "id", False),
    ("companies", "is_active", False),
    ("companies", "name", False),
    ("companies", "tenant_id", False),
    ("contacts", "company_id", False),
    ("contacts", "created_at", False),
    ("contacts", "email", False),
    ("contacts", "first_name", False),
    ("contacts", "id", False),
    ("contacts", "is_active", False),
    ("contacts", "last_name", False),
    ("contacts", "phone", False),
    ("contacts", "tenant_id", False),
    ("knowledge_base_docs", "ai_agent_id", False),
    ("knowledge_base_docs", "created_at", False),
    ("knowledge_base_docs", "id", False),
    ("knowledge_base_docs", "tenant_id", False),
    ("knowledge_base_docs", "title", False),
    ("phone_numbers", "created_at", False),
    ("phone_numbers", "id", False),
    ("phone_numbers", "is_active", False),
    ("phone_numbers", "tenant_id", False),
    ("subscriptions", "created_at", False),
    ("subscriptions", "id", False),
    ("subscriptions", "stripe_subscription_id", False),
    ("subscriptions", "tenant_id", False),
    ("tenants", "created_at", False),
    ("tenants", "email", True),
    ("tenants", "is_active", False),
    ("tenants", "name", False),
    ("tenants", "slug", True),
    ("tenants", "stripe_customer_id", False),
    ("users", "created_at", False),
    ("users", "email", False),
    ("users", "is_active", False),
    ("users", "role", False),
    ("users", "tenant_id", False),
]


def upgrade() -> None:
    op.alter_column("appointments", "metadata", new_column_name="apt_metadata")
    op.alter_column("calls", "metadata", new_column_name="call_metadata")
    op.alter_column("knowledge_base_docs", "metadata", new_column_name="doc_metadata")

    op.drop_constraint("api_keys_key_key", "api_keys", type_="unique")
    op.drop_constraint("tenants_email_key", "tenants", type_="unique")
    op.drop_constraint("tenants_slug_key", "tenants", type_="unique")

    for table, column, unique in NEW_INDEXES:
        op.create_index(f"ix_{table}_{column}", table, [column], unique=unique)


def downgrade() -> None:
    for table, column, _unique in reversed(NEW_INDEXES):
        op.drop_index(f"ix_{table}_{column}", table_name=table)

    op.create_unique_constraint("tenants_slug_key", "tenants", ["slug"])
    op.create_unique_constraint("tenants_email_key", "tenants", ["email"])
    op.create_unique_constraint("api_keys_key_key", "api_keys", ["key"])

    op.alter_column("knowledge_base_docs", "doc_metadata", new_column_name="metadata")
    op.alter_column("calls", "call_metadata", new_column_name="metadata")
    op.alter_column("appointments", "apt_metadata", new_column_name="metadata")
