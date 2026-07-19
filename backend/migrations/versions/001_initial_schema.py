"""Initial database schema

Revision ID: 001
Revises:
Create Date: 2024-01-15 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = '001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create enums
    tenanttype_enum = postgresql.ENUM('startup', 'small_business', 'enterprise', name='tenantenum')
    tenanttype_enum.create(op.get_bind(), checkfirst=True)

    plantype_enum = postgresql.ENUM('starter', 'professional', 'business', 'enterprise', name='planenum')
    plantype_enum.create(op.get_bind(), checkfirst=True)

    roletype_enum = postgresql.ENUM('super_admin', 'tenant_owner', 'manager', 'receptionist', 'sales', 'support', 'viewer', name='roleenum')
    roletype_enum.create(op.get_bind(), checkfirst=True)

    callstatus_enum = postgresql.ENUM('incoming', 'ringing', 'connected', 'on_hold', 'transferred', 'completed', 'missed', 'failed', name='callstatusenum')
    callstatus_enum.create(op.get_bind(), checkfirst=True)

    apptstatus_enum = postgresql.ENUM('scheduled', 'confirmed', 'completed', 'cancelled', 'rescheduled', 'no_show', name='appointmentstatusenum')
    apptstatus_enum.create(op.get_bind(), checkfirst=True)

    # Create tenants table
    op.create_table(
        'tenants',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('slug', sa.String(255), nullable=False, unique=True),
        sa.Column('type', tenanttype_enum, nullable=False, server_default='small_business'),
        sa.Column('plan', plantype_enum, nullable=False, server_default='starter'),
        sa.Column('email', sa.String(255), nullable=False, unique=True),
        sa.Column('phone', sa.String(20)),
        sa.Column('address', sa.String(500)),
        sa.Column('city', sa.String(100)),
        sa.Column('state', sa.String(50)),
        sa.Column('postal_code', sa.String(20)),
        sa.Column('country', sa.String(100)),
        sa.Column('industry', sa.String(100)),
        sa.Column('website', sa.String(500)),
        sa.Column('timezone', sa.String(50), server_default='UTC'),
        sa.Column('features', postgresql.JSONB(), server_default='{}'),
        sa.Column('settings', postgresql.JSONB(), server_default='{}'),
        sa.Column('is_active', sa.Boolean(), server_default='true'),
        sa.Column('is_verified', sa.Boolean(), server_default='false'),
        sa.Column('verification_token', sa.String(255)),
        sa.Column('stripe_customer_id', sa.String(255)),
        sa.Column('billing_email', sa.String(255)),
        sa.Column('payment_method_id', sa.String(255)),
        sa.Column('logo_url', sa.String(500)),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_tenants_id', 'tenants', ['id'])
    op.create_index('idx_tenant_slug', 'tenants', ['slug'])
    op.create_index('idx_tenant_email', 'tenants', ['email'])
    op.create_index('idx_tenant_active', 'tenants', ['is_active'])

    # Create users table
    op.create_table(
        'users',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('email', sa.String(255), nullable=False),
        sa.Column('password_hash', sa.String(500)),
        sa.Column('first_name', sa.String(100)),
        sa.Column('last_name', sa.String(100)),
        sa.Column('phone', sa.String(20)),
        sa.Column('avatar_url', sa.String(500)),
        sa.Column('role', roletype_enum, nullable=False, server_default='receptionist'),
        sa.Column('permissions', postgresql.JSONB(), server_default='{}'),
        sa.Column('is_active', sa.Boolean(), server_default='true'),
        sa.Column('email_verified', sa.Boolean(), server_default='false'),
        sa.Column('requires_password_change', sa.Boolean(), server_default='false'),
        sa.Column('two_factor_enabled', sa.Boolean(), server_default='false'),
        sa.Column('two_factor_secret', sa.String(255)),
        sa.Column('last_login', sa.DateTime()),
        sa.Column('login_attempts', sa.Integer(), server_default='0'),
        sa.Column('locked_until', sa.DateTime()),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'email', name='uq_user_tenant_email')
    )
    op.create_index('ix_users_id', 'users', ['id'])
    op.create_index('idx_user_tenant_email', 'users', ['tenant_id', 'email'])
    op.create_index('idx_user_active', 'users', ['is_active'])

    # Create AI Agents table
    op.create_table(
        'ai_agents',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('description', sa.Text()),
        sa.Column('voice_id', sa.String(100), server_default='21m00Tcm4TlvDq8ikWAM'),
        sa.Column('voice_speed', sa.Float(), server_default='1.0'),
        sa.Column('voice_pitch', sa.Float(), server_default='1.0'),
        sa.Column('system_prompt', sa.Text()),
        sa.Column('temperature', sa.Float(), server_default='0.7'),
        sa.Column('max_tokens', sa.Integer(), server_default='2000'),
        sa.Column('model', sa.String(50), server_default='gpt-4-turbo-preview'),
        sa.Column('greeting', sa.Text()),
        sa.Column('closing_message', sa.Text()),
        sa.Column('transfer_prompt', sa.Text()),
        sa.Column('escalation_keywords', postgresql.ARRAY(sa.String()), server_default='{}'),
        sa.Column('forbidden_topics', postgresql.ARRAY(sa.String()), server_default='{}'),
        sa.Column('can_book_appointments', sa.Boolean(), server_default='true'),
        sa.Column('can_transfer_calls', sa.Boolean(), server_default='true'),
        sa.Column('can_qualify_leads', sa.Boolean(), server_default='true'),
        sa.Column('can_send_sms', sa.Boolean(), server_default='false'),
        sa.Column('is_active', sa.Boolean(), server_default='true'),
        sa.Column('is_trained', sa.Boolean(), server_default='false'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_agent_tenant', 'ai_agents', ['tenant_id'])

    # Create Phone Numbers table
    op.create_table(
        'phone_numbers',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('number', sa.String(20), nullable=False),
        sa.Column('country', sa.String(2)),
        sa.Column('area_code', sa.String(10)),
        sa.Column('is_verified', sa.Boolean(), server_default='false'),
        sa.Column('provider', sa.String(50), server_default='twilio'),
        sa.Column('provider_phone_id', sa.String(255)),
        sa.Column('ai_agent_id', postgresql.UUID(as_uuid=True)),
        sa.Column('forwarding_number', sa.String(20)),
        sa.Column('voicemail_enabled', sa.Boolean(), server_default='true'),
        sa.Column('recording_enabled', sa.Boolean(), server_default='true'),
        sa.Column('is_active', sa.Boolean(), server_default='true'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.ForeignKeyConstraint(['ai_agent_id'], ['ai_agents.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'number', name='uq_phone_tenant_number')
    )
    op.create_index('idx_phone_active', 'phone_numbers', ['is_active'])

    # Create Contacts table
    op.create_table(
        'contacts',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('company_id', postgresql.UUID(as_uuid=True)),
        sa.Column('first_name', sa.String(100), nullable=False),
        sa.Column('last_name', sa.String(100)),
        sa.Column('email', sa.String(255)),
        sa.Column('phone', sa.String(20)),
        sa.Column('job_title', sa.String(100)),
        sa.Column('department', sa.String(100)),
        sa.Column('address', sa.String(500)),
        sa.Column('city', sa.String(100)),
        sa.Column('state', sa.String(50)),
        sa.Column('postal_code', sa.String(20)),
        sa.Column('country', sa.String(100)),
        sa.Column('lead_status', sa.String(50)),
        sa.Column('lead_score', sa.Float(), server_default='0'),
        sa.Column('source', sa.String(100)),
        sa.Column('priority', sa.String(50)),
        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}'),
        sa.Column('custom_fields', postgresql.JSONB(), server_default='{}'),
        sa.Column('is_active', sa.Boolean(), server_default='true'),
        sa.Column('last_contacted', sa.DateTime()),
        sa.Column('next_follow_up', sa.DateTime()),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_contact_tenant_email', 'contacts', ['tenant_id', 'email'])
    op.create_index('idx_contact_tenant_phone', 'contacts', ['tenant_id', 'phone'])
    op.create_index('idx_contact_lead_status', 'contacts', ['lead_status'])

    # Create Companies table
    op.create_table(
        'companies',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('industry', sa.String(100)),
        sa.Column('website', sa.String(500)),
        sa.Column('phone', sa.String(20)),
        sa.Column('email', sa.String(255)),
        sa.Column('address', sa.String(500)),
        sa.Column('city', sa.String(100)),
        sa.Column('state', sa.String(50)),
        sa.Column('postal_code', sa.String(20)),
        sa.Column('country', sa.String(100)),
        sa.Column('employee_count', sa.Integer()),
        sa.Column('annual_revenue', sa.Float()),
        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}'),
        sa.Column('custom_fields', postgresql.JSONB(), server_default='{}'),
        sa.Column('is_active', sa.Boolean(), server_default='true'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_company_tenant_name', 'companies', ['tenant_id', 'name'])

    # Add company_id FK to contacts
    op.create_foreign_key('fk_contacts_company_id', 'contacts', 'companies', ['company_id'], ['id'])

    # Create Appointments table
    op.create_table(
        'appointments',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('contact_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('title', sa.String(255), nullable=False),
        sa.Column('description', sa.Text()),
        sa.Column('start_time', sa.DateTime(), nullable=False),
        sa.Column('end_time', sa.DateTime(), nullable=False),
        sa.Column('timezone', sa.String(50), server_default='UTC'),
        sa.Column('status', apptstatus_enum, server_default='scheduled'),
        sa.Column('calendar_provider', sa.String(50)),
        sa.Column('calendar_event_id', sa.String(255)),
        sa.Column('assigned_to', sa.String(100)),
        sa.Column('attendees', postgresql.ARRAY(sa.String()), server_default='{}'),
        sa.Column('metadata', postgresql.JSONB(), server_default='{}'),
        sa.Column('reminder_sent', sa.Boolean(), server_default='false'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.ForeignKeyConstraint(['contact_id'], ['contacts.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_appointment_tenant_start', 'appointments', ['tenant_id', 'start_time'])
    op.create_index('idx_appointment_status', 'appointments', ['status'])

    # Create Calls table
    op.create_table(
        'calls',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('phone_number_id', postgresql.UUID(as_uuid=True)),
        sa.Column('contact_id', postgresql.UUID(as_uuid=True)),
        sa.Column('ai_agent_id', postgresql.UUID(as_uuid=True)),
        sa.Column('call_sid', sa.String(255)),
        sa.Column('from_number', sa.String(20)),
        sa.Column('to_number', sa.String(20)),
        sa.Column('direction', sa.String(20)),
        sa.Column('status', callstatus_enum, server_default='incoming'),
        sa.Column('started_at', sa.DateTime()),
        sa.Column('ended_at', sa.DateTime()),
        sa.Column('duration_seconds', sa.Integer(), server_default='0'),
        sa.Column('recording_url', sa.String(500)),
        sa.Column('recording_duration', sa.Integer()),
        sa.Column('transcript', sa.Text()),
        sa.Column('transcript_confidence', sa.Float()),
        sa.Column('summary', sa.Text()),
        sa.Column('sentiment', sa.String(50)),
        sa.Column('intent', sa.String(255)),
        sa.Column('entities', postgresql.JSONB(), server_default='{}'),
        sa.Column('lead_score', sa.Float()),
        sa.Column('appointment_scheduled', sa.Boolean(), server_default='false'),
        sa.Column('call_outcome', sa.String(100)),
        sa.Column('metadata', postgresql.JSONB(), server_default='{}'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.ForeignKeyConstraint(['phone_number_id'], ['phone_numbers.id']),
        sa.ForeignKeyConstraint(['contact_id'], ['contacts.id']),
        sa.ForeignKeyConstraint(['ai_agent_id'], ['ai_agents.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_call_tenant_date', 'calls', ['tenant_id', 'started_at'])
    op.create_index('idx_call_status', 'calls', ['status'])
    op.create_index('idx_call_contact', 'calls', ['contact_id'])

    # Create Knowledge Base Docs table
    op.create_table(
        'knowledge_base_docs',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('ai_agent_id', postgresql.UUID(as_uuid=True)),
        sa.Column('title', sa.String(500), nullable=False),
        sa.Column('content', sa.Text()),
        sa.Column('source_url', sa.String(500)),
        sa.Column('document_type', sa.String(50)),
        sa.Column('file_url', sa.String(500)),
        sa.Column('chunks', postgresql.JSONB(), server_default='{}'),
        sa.Column('embeddings', postgresql.JSONB(), server_default='{}'),
        sa.Column('is_indexed', sa.Boolean(), server_default='false'),
        sa.Column('version', sa.Integer(), server_default='1'),
        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}'),
        sa.Column('metadata', postgresql.JSONB(), server_default='{}'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.ForeignKeyConstraint(['ai_agent_id'], ['ai_agents.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_doc_tenant', 'knowledge_base_docs', ['tenant_id'])

    # Create Automations table
    op.create_table(
        'automations',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('description', sa.Text()),
        sa.Column('trigger', sa.String(100)),
        sa.Column('trigger_config', postgresql.JSONB(), server_default='{}'),
        sa.Column('conditions', postgresql.JSONB(), server_default='{}'),
        sa.Column('actions', postgresql.JSONB(), server_default='{}'),
        sa.Column('is_active', sa.Boolean(), server_default='true'),
        sa.Column('is_tested', sa.Boolean(), server_default='false'),
        sa.Column('executions', sa.Integer(), server_default='0'),
        sa.Column('last_executed', sa.DateTime()),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_automation_tenant', 'automations', ['tenant_id'])

    # Create Subscriptions table
    op.create_table(
        'subscriptions',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('plan', plantype_enum, nullable=False),
        sa.Column('stripe_subscription_id', sa.String(255)),
        sa.Column('status', sa.String(50)),
        sa.Column('billing_cycle_start', sa.DateTime()),
        sa.Column('billing_cycle_end', sa.DateTime()),
        sa.Column('amount_monthly', sa.Float()),
        sa.Column('currency', sa.String(3), server_default='USD'),
        sa.Column('trial_start', sa.DateTime()),
        sa.Column('trial_end', sa.DateTime()),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('cancelled_at', sa.DateTime()),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.PrimaryKeyConstraint('id')
    )

    # Create API Keys table
    op.create_table(
        'api_keys',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('key', sa.String(255), nullable=False, unique=True),
        sa.Column('key_hash', sa.String(255)),
        sa.Column('name', sa.String(255)),
        sa.Column('permissions', postgresql.ARRAY(sa.String()), server_default='{}'),
        sa.Column('is_active', sa.Boolean(), server_default='true'),
        sa.Column('last_used', sa.DateTime()),
        sa.Column('expires_at', sa.DateTime()),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_api_key_active', 'api_keys', ['is_active'])

    # Create Audit Logs table
    op.create_table(
        'audit_logs',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('user_id', postgresql.UUID(as_uuid=True)),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('action', sa.String(255), nullable=False),
        sa.Column('resource_type', sa.String(100)),
        sa.Column('resource_id', sa.String(255)),
        sa.Column('changes', postgresql.JSONB(), server_default='{}'),
        sa.Column('ip_address', sa.String(50)),
        sa.Column('user_agent', sa.Text()),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_audit_tenant', 'audit_logs', ['tenant_id'])
    op.create_index('idx_audit_created', 'audit_logs', ['created_at'])


def downgrade() -> None:
    # Drop all tables in reverse order
    op.drop_table('audit_logs')
    op.drop_table('api_keys')
    op.drop_table('subscriptions')
    op.drop_table('automations')
    op.drop_table('knowledge_base_docs')
    op.drop_table('calls')
    op.drop_table('appointments')
    op.drop_table('companies')
    op.drop_table('contacts')
    op.drop_table('phone_numbers')
    op.drop_table('ai_agents')
    op.drop_table('users')
    op.drop_table('tenants')

    # Drop enums
    enum_types = ['appointmentstatusenum', 'callstatusenum', 'roleenum', 'planenum', 'tenantenum']
    for enum_type in enum_types:
        op.execute(f'DROP TYPE IF EXISTS {enum_type}')
