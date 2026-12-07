import uuid
from sqlalchemy import (
    Column, String, Integer, BigInteger, Float, Boolean, DateTime, Date, Numeric, Text, ForeignKey, Index, UniqueConstraint, func, text
)
from sqlalchemy.dialects.postgresql import UUID, JSONB, ARRAY
from sqlalchemy.orm import relationship
from app.database import Base


class TenantEnum:
    STARTUP = "startup"
    SMALL_BUSINESS = "small_business"
    ENTERPRISE = "enterprise"


class PlanEnum:
    STARTER = "starter"
    PROFESSIONAL = "professional"
    BUSINESS = "business"
    ENTERPRISE = "enterprise"


class OneTimeToken(Base):
    """A single-use token for password reset, email verification or an invitation.

    Only the SHA-256 of the token is stored. The raw token exists only in the email sent to the user.
    """

    __tablename__ = "one_time_tokens"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=True, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)
    purpose = Column(String(30), nullable=False, index=True)
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    payload = Column(JSONB, nullable=True)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)


class RoleEnum:
    SUPER_ADMIN = "super_admin"
    TENANT_OWNER = "tenant_owner"
    MANAGER = "manager"
    RECEPTIONIST = "receptionist"
    SALES = "sales"
    SUPPORT = "support"
    VIEWER = "viewer"


class CallStatusEnum:
    INCOMING = "incoming"
    RINGING = "ringing"
    CONNECTED = "connected"
    ON_HOLD = "on_hold"
    TRANSFERRED = "transferred"
    COMPLETED = "completed"
    MISSED = "missed"
    FAILED = "failed"


class AppointmentStatusEnum:
    SCHEDULED = "scheduled"
    CONFIRMED = "confirmed"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    RESCHEDULED = "rescheduled"
    NO_SHOW = "no_show"
    # A request made by a caller or the AI receptionist. Staff confirm the time, so it has none yet.
    REQUESTED = "requested"


class ConsentChannelEnum:
    VOICE = "voice"
    SMS = "sms"
    EMAIL = "email"
    WHATSAPP = "whatsapp"


class ConsentStatusEnum:
    GRANTED = "granted"
    REVOKED = "revoked"


class JobStatusEnum:
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    DEAD = "dead"


# ==================== Core Tenant & User Models ====================

class Tenant(Base):
    """Multi-tenant organization"""
    __tablename__ = "tenants"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    name = Column(String(255), nullable=False, index=True)
    slug = Column(String(255), nullable=False, unique=True, index=True)
    type = Column(String(50), nullable=False, default=TenantEnum.SMALL_BUSINESS)
    plan = Column(String(50), nullable=False, default=PlanEnum.STARTER)

    # Contact info
    email = Column(String(255), nullable=False, unique=True, index=True)
    phone = Column(String(20))
    address = Column(String(500))
    city = Column(String(100))
    state = Column(String(50))
    postal_code = Column(String(20))
    country = Column(String(100))

    # Company info
    industry = Column(String(100))  # Law, Dentist, Medical, etc.
    website = Column(String(500))
    timezone = Column(String(50), default="UTC")

    # Features
    features = Column(JSONB, default={})  # Feature flags
    settings = Column(JSONB, default={})  # Custom settings

    # Status
    is_active = Column(Boolean, default=True, index=True)
    is_verified = Column(Boolean, default=False)
    verification_token = Column(String(255), nullable=True)
    # Set by a platform administrator. While suspended, is_active is false and every tenant request is refused.
    suspended_at = Column(DateTime, nullable=True)
    suspension_reason = Column(String(500), nullable=True)

    # Billing
    stripe_customer_id = Column(String(255), nullable=True, index=True)
    billing_email = Column(String(255))
    payment_method_id = Column(String(255))

    # Metadata
    logo_url = Column(String(500))
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relationships
    users = relationship("User", back_populates="tenant", cascade="all, delete-orphan")
    phone_numbers = relationship("PhoneNumber", back_populates="tenant", cascade="all, delete-orphan")
    calls = relationship("Call", back_populates="tenant", cascade="all, delete-orphan")
    contacts = relationship("Contact", back_populates="tenant", cascade="all, delete-orphan")
    appointments = relationship("Appointment", back_populates="tenant", cascade="all, delete-orphan")
    ai_agents = relationship("AIAgent", back_populates="tenant", cascade="all, delete-orphan")
    knowledge_base_docs = relationship("KnowledgeBaseDoc", back_populates="tenant", cascade="all, delete-orphan")
    automations = relationship("Automation", back_populates="tenant", cascade="all, delete-orphan")

    __table_args__ = (
        Index('idx_tenant_slug', 'slug'),
        Index('idx_tenant_email', 'email'),
        Index('idx_tenant_active', 'is_active'),
    )


class User(Base):
    """User account"""
    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)

    # Auth
    email = Column(String(255), nullable=False, index=True)
    password_hash = Column(String(500))

    # Profile
    first_name = Column(String(100))
    last_name = Column(String(100))
    phone = Column(String(20))
    avatar_url = Column(String(500))

    # Role & Permissions
    role = Column(String(50), nullable=False, default=RoleEnum.RECEPTIONIST, index=True)
    permissions = Column(JSONB, default={})  # Custom permissions

    # Auth Settings
    is_active = Column(Boolean, default=True, index=True)
    email_verified = Column(Boolean, default=False)
    requires_password_change = Column(Boolean, default=False)

    # 2FA
    two_factor_enabled = Column(Boolean, default=False)
    two_factor_secret = Column(String(255), nullable=True)

    # Session
    last_login = Column(DateTime, nullable=True)
    login_attempts = Column(Integer, default=0)
    locked_until = Column(DateTime, nullable=True)
    # Bumped on logout. Tokens carry the value they were issued with and stop working once it changes.
    token_version = Column(Integer, nullable=False, default=0, server_default="0")

    # Metadata
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relationships
    tenant = relationship("Tenant", back_populates="users")
    api_keys = relationship("APIKey", back_populates="user", cascade="all, delete-orphan")
    audit_logs = relationship("AuditLog", back_populates="user", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint('tenant_id', 'email', name='uq_user_tenant_email'),
        Index('idx_user_tenant_email', 'tenant_id', 'email'),
        Index('idx_user_active', 'is_active'),
    )


# ==================== Phone & Call Models ====================

class PhoneNumber(Base):
    """Phone number associated with tenant"""
    __tablename__ = "phone_numbers"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)

    # Phone details
    number = Column(String(20), nullable=False)
    country = Column(String(2))
    area_code = Column(String(10))
    is_verified = Column(Boolean, default=False)

    # Provider
    provider = Column(String(50), default="twilio")  # twilio, telnyx, etc.
    provider_phone_id = Column(String(255), nullable=True)

    # Configuration
    ai_agent_id = Column(UUID(as_uuid=True), ForeignKey("ai_agents.id"), nullable=True)
    forwarding_number = Column(String(20), nullable=True)
    voicemail_enabled = Column(Boolean, default=True)
    recording_enabled = Column(Boolean, default=True)

    # Status
    is_active = Column(Boolean, default=True, index=True)

    # Metadata
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relationships
    tenant = relationship("Tenant", back_populates="phone_numbers")
    ai_agent = relationship("AIAgent", back_populates="phone_numbers")
    calls = relationship("Call", back_populates="phone_number")

    __table_args__ = (
        UniqueConstraint('tenant_id', 'number', name='uq_phone_tenant_number'),
        Index('idx_phone_active', 'is_active'),
    )


class Call(Base):
    """Phone call record"""
    __tablename__ = "calls"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    phone_number_id = Column(UUID(as_uuid=True), ForeignKey("phone_numbers.id"), nullable=True, index=True)
    contact_id = Column(UUID(as_uuid=True), ForeignKey("contacts.id"), nullable=True, index=True)
    ai_agent_id = Column(UUID(as_uuid=True), ForeignKey("ai_agents.id"), nullable=True, index=True)

    # Call Details
    call_sid = Column(String(255), nullable=True, index=True)  # Twilio SID
    from_number = Column(String(20))
    to_number = Column(String(20))
    direction = Column(String(20))  # inbound, outbound

    # Call Status
    status = Column(String(50), default=CallStatusEnum.INCOMING, index=True)

    # Duration
    started_at = Column(DateTime, nullable=True, index=True)
    ended_at = Column(DateTime, nullable=True)
    duration_seconds = Column(Integer, default=0)

    # Recording & Transcription
    recording_url = Column(String(500), nullable=True)
    recording_duration = Column(Integer, nullable=True)
    transcript = Column(Text, nullable=True)
    transcript_confidence = Column(Float, nullable=True)

    # AI Processing
    summary = Column(Text, nullable=True)
    sentiment = Column(String(50))  # positive, neutral, negative
    intent = Column(String(255), nullable=True)
    entities = Column(JSONB, default={})

    # Call Analysis
    lead_score = Column(Float, nullable=True)
    appointment_scheduled = Column(Boolean, default=False)
    call_outcome = Column(String(100), nullable=True)  # booked, qualified, transferred, etc.

    # Metadata
    call_metadata = Column(JSONB, default={})
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relationships
    tenant = relationship("Tenant", back_populates="calls")
    phone_number = relationship("PhoneNumber", back_populates="calls")
    contact = relationship("Contact", back_populates="calls")
    ai_agent = relationship("AIAgent", back_populates="calls")

    __table_args__ = (
        Index('idx_call_tenant_date', 'tenant_id', 'started_at'),
        Index('idx_call_status', 'status'),
        Index('idx_call_contact', 'contact_id'),
        # One call record per provider call in a workspace, so webhook retries cannot duplicate it.
        Index(
            'uq_calls_tenant_call_sid',
            'tenant_id',
            'call_sid',
            unique=True,
            postgresql_where=text('call_sid IS NOT NULL'),
        ),
    )


# ==================== CRM Models ====================

class Contact(Base):
    """CRM Contact"""
    __tablename__ = "contacts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id"), nullable=True, index=True)

    # Contact Info
    first_name = Column(String(100), nullable=False, index=True)
    last_name = Column(String(100), index=True)
    email = Column(String(255), index=True)
    phone = Column(String(20), index=True)

    # Details
    job_title = Column(String(100))
    department = Column(String(100))
    address = Column(String(500))
    city = Column(String(100))
    state = Column(String(50))
    postal_code = Column(String(20))
    country = Column(String(100))

    # Lead Info
    lead_status = Column(String(50))  # new, qualified, unqualified, junk
    lead_score = Column(Float, default=0)
    source = Column(String(100))  # call, email, form, etc.
    priority = Column(String(50))  # high, medium, low

    # Tags & Custom Fields
    tags = Column(ARRAY(String), default=[])
    custom_fields = Column(JSONB, default={})

    # Status
    is_active = Column(Boolean, default=True, index=True)
    last_contacted = Column(DateTime, nullable=True)
    next_follow_up = Column(DateTime, nullable=True)

    # Metadata
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relationships
    tenant = relationship("Tenant", back_populates="contacts")
    company = relationship("Company", back_populates="contacts")
    calls = relationship("Call", back_populates="contact")
    appointments = relationship("Appointment", back_populates="contact")

    __table_args__ = (
        Index('idx_contact_tenant_email', 'tenant_id', 'email'),
        Index('idx_contact_tenant_phone', 'tenant_id', 'phone'),
        Index('idx_contact_lead_status', 'lead_status'),
    )


class Company(Base):
    """CRM Company"""
    __tablename__ = "companies"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)

    # Company Info
    name = Column(String(255), nullable=False, index=True)
    industry = Column(String(100))
    website = Column(String(500))
    phone = Column(String(20))
    email = Column(String(255))

    # Details
    address = Column(String(500))
    city = Column(String(100))
    state = Column(String(50))
    postal_code = Column(String(20))
    country = Column(String(100))

    # Business Info
    employee_count = Column(Integer)
    annual_revenue = Column(Float)

    # Tags & Custom Fields
    tags = Column(ARRAY(String), default=[])
    custom_fields = Column(JSONB, default={})

    # Status
    is_active = Column(Boolean, default=True, index=True)

    # Metadata
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relationships
    contacts = relationship("Contact", back_populates="company", cascade="all, delete-orphan")

    __table_args__ = (
        Index('idx_company_tenant_name', 'tenant_id', 'name'),
    )


# ==================== Appointment Models ====================

class Appointment(Base):
    """Scheduled appointment"""
    __tablename__ = "appointments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    contact_id = Column(UUID(as_uuid=True), ForeignKey("contacts.id"), nullable=False, index=True)

    # Appointment Details
    title = Column(String(255), nullable=False)
    description = Column(Text)

    # Date & Time
    # Null only for requests that staff have not yet scheduled (status "requested").
    start_time = Column(DateTime, nullable=True, index=True)
    end_time = Column(DateTime, nullable=True)
    timezone = Column(String(50), default="UTC")

    # Status
    status = Column(String(50), default=AppointmentStatusEnum.SCHEDULED, index=True)

    # Calendar
    calendar_provider = Column(String(50))  # google, outlook, apple
    calendar_event_id = Column(String(255), nullable=True)

    # Attendees
    assigned_to = Column(String(100), nullable=True)
    attendees = Column(ARRAY(String), default=[])

    # Metadata
    apt_metadata = Column(JSONB, default={})
    reminder_sent = Column(Boolean, default=False)

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relationships
    tenant = relationship("Tenant", back_populates="appointments")
    contact = relationship("Contact", back_populates="appointments")

    __table_args__ = (
        Index('idx_appointment_tenant_start', 'tenant_id', 'start_time'),
        Index('idx_appointment_status', 'status'),
    )


# ==================== AI Agent Models ====================

class AIAgent(Base):
    """AI Receptionist Agent"""
    __tablename__ = "ai_agents"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)

    # Agent Details
    name = Column(String(255), nullable=False, index=True)
    description = Column(Text)

    # Voice Settings
    voice_id = Column(String(100), default="21m00Tcm4TlvDq8ikWAM")  # ElevenLabs voice
    voice_speed = Column(Float, default=1.0)
    voice_pitch = Column(Float, default=1.0)

    # AI Configuration
    system_prompt = Column(Text)
    temperature = Column(Float, default=0.7)
    max_tokens = Column(Integer, default=2000)
    model = Column(String(50), default="gpt-4-turbo-preview")

    # Behavior
    greeting = Column(Text)
    closing_message = Column(Text)
    transfer_prompt = Column(Text)
    escalation_keywords = Column(ARRAY(String), default=[])
    forbidden_topics = Column(ARRAY(String), default=[])

    # Features
    can_book_appointments = Column(Boolean, default=True)
    can_transfer_calls = Column(Boolean, default=True)
    can_qualify_leads = Column(Boolean, default=True)
    can_send_sms = Column(Boolean, default=False)

    # Status
    is_active = Column(Boolean, default=True, index=True)
    is_trained = Column(Boolean, default=False)

    # Metadata
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relationships
    tenant = relationship("Tenant", back_populates="ai_agents")
    phone_numbers = relationship("PhoneNumber", back_populates="ai_agent")
    calls = relationship("Call", back_populates="ai_agent")
    knowledge_base_docs = relationship("KnowledgeBaseDoc", back_populates="ai_agent")

    __table_args__ = (
        Index('idx_agent_tenant', 'tenant_id'),
    )


# ==================== Knowledge Base Models ====================

class KnowledgeBaseDoc(Base):
    """Knowledge Base Document"""
    __tablename__ = "knowledge_base_docs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    ai_agent_id = Column(UUID(as_uuid=True), ForeignKey("ai_agents.id"), nullable=True, index=True)

    # Document Details
    title = Column(String(500), nullable=False, index=True)
    content = Column(Text)
    source_url = Column(String(500))

    # Document Type
    document_type = Column(String(50))  # pdf, docx, website, faq, etc.
    file_url = Column(String(500))

    # Processing
    chunks = Column(JSONB, default={})  # Text chunks for RAG
    embeddings = Column(JSONB, default={})  # Vector embeddings
    is_indexed = Column(Boolean, default=False)

    # Metadata
    version = Column(Integer, default=1)
    tags = Column(ARRAY(String), default=[])
    doc_metadata = Column(JSONB, default={})

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relationships
    tenant = relationship("Tenant", back_populates="knowledge_base_docs")
    ai_agent = relationship("AIAgent", back_populates="knowledge_base_docs")

    __table_args__ = (
        Index('idx_doc_tenant', 'tenant_id'),
    )


# ==================== Automation Models ====================

class Automation(Base):
    """Workflow Automation"""
    __tablename__ = "automations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)

    # Automation Details
    name = Column(String(255), nullable=False)
    description = Column(Text)

    # Workflow
    trigger = Column(String(100))  # call_ended, appointment_booked, etc.
    trigger_config = Column(JSONB, default={})

    conditions = Column(JSONB, default={})  # Filter conditions
    actions = Column(JSONB, default={})  # Actions to execute

    # Status
    is_active = Column(Boolean, default=True, index=True)
    is_tested = Column(Boolean, default=False)

    # Stats
    executions = Column(Integer, default=0)
    last_executed = Column(DateTime, nullable=True)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # When a scheduled rule fires next (UTC, naive). Null for rules triggered by events.
    next_run_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relationships
    tenant = relationship("Tenant", back_populates="automations")

    __table_args__ = (
        Index('idx_automation_tenant', 'tenant_id'),
        Index('ix_automations_tenant_trigger', 'tenant_id', 'trigger'),
        Index('ix_automations_due', 'is_active', 'next_run_at'),
    )


class AutomationRunStatusEnum:
    QUEUED = "queued"
    RUNNING = "running"
    # A step failed and the job is waiting out its backoff before the next attempt.
    RETRYING = "retrying"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    # The rule was disabled or deleted before the run started, or its conditions were not met.
    SKIPPED = "skipped"
    ALL = (QUEUED, RUNNING, RETRYING, SUCCEEDED, FAILED, SKIPPED)
    TERMINAL = (SUCCEEDED, FAILED, SKIPPED)


class AutomationStepStatusEnum:
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    # A consent or frequency policy refused the send. Recorded, never retried.
    BLOCKED = "blocked"
    # Not applicable to this event, for example no contact is linked.
    SKIPPED = "skipped"
    # Retries are exhausted.
    FAILED = "failed"
    DONE = (SUCCEEDED, BLOCKED, SKIPPED)


class AutomationRun(Base):
    """One firing of a rule. Holds a snapshot of the rule at fire time, and a log of each step's outcome."""
    __tablename__ = "automation_runs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    # SET NULL so the history of a deleted rule survives it. automation_name keeps the name.
    automation_id = Column(UUID(as_uuid=True), ForeignKey("automations.id", ondelete="SET NULL"), nullable=True, index=True)
    automation_name = Column(String(255), nullable=False)
    trigger = Column(String(100), nullable=False, index=True)
    # Unique per firing. A scheduled slot for one contact, or one event, creates at most one run.
    dedupe_key = Column(String(255), nullable=False, unique=True)
    subject_type = Column(String(20), nullable=True)
    subject_id = Column(UUID(as_uuid=True), nullable=True)
    contact_id = Column(UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True, index=True)

    status = Column(String(20), nullable=False, default=AutomationRunStatusEnum.QUEUED, server_default=AutomationRunStatusEnum.QUEUED, index=True)
    reason = Column(String(255), nullable=True)
    # Subject fields the conditions were checked against, and the owner of the subject if it has one.
    context = Column(JSONB, nullable=False, default=dict, server_default="{}")
    # Copy of the rule's actions at fire time. Editing the rule does not change a run already queued.
    actions = Column(JSONB, nullable=False, default=list, server_default="[]")
    steps = Column(JSONB, nullable=False, default=list, server_default="[]")
    attempts = Column(Integer, nullable=False, default=0, server_default="0")
    manual_retries = Column(Integer, nullable=False, default=0, server_default="0")
    last_error = Column(String(500), nullable=True)

    created_at = Column(DateTime, server_default=func.now(), nullable=False, index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    completed_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_automation_runs_tenant_created", "tenant_id", "created_at"),
    )


class UserNotification(Base):
    """An in-app message for a staff member, written by a rule's notify step."""
    __tablename__ = "user_notifications"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    run_id = Column(UUID(as_uuid=True), ForeignKey("automation_runs.id", ondelete="SET NULL"), nullable=True, index=True)
    title = Column(String(255), nullable=False)
    body = Column(Text, nullable=False)
    read_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False, index=True)

    __table_args__ = (
        Index("ix_user_notifications_user_unread", "tenant_id", "user_id", "read_at"),
    )


# ==================== Billing & API Models ====================

class Subscription(Base):
    """Tenant Subscription"""
    __tablename__ = "subscriptions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)

    # Plan
    plan = Column(String(50), nullable=False)
    stripe_subscription_id = Column(String(255), nullable=True, index=True)

    # Billing
    status = Column(String(50))  # active, trialing, past_due, cancelled
    billing_cycle_start = Column(DateTime)
    billing_cycle_end = Column(DateTime)

    # Pricing
    amount_monthly = Column(Float)
    currency = Column(String(3), default="USD")

    # Stripe mirror. stripe_event_at is the Stripe event time of the newest state applied,
    # so an older webhook delivered late cannot overwrite newer state.
    stripe_subscription_item_id = Column(String(255), nullable=True)
    stripe_price_id = Column(String(255), nullable=True)
    cancel_at_period_end = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    stripe_event_at = Column(DateTime, nullable=True)

    # Trial
    trial_start = Column(DateTime, nullable=True)
    trial_end = Column(DateTime, nullable=True)

    # Metadata
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
    cancelled_at = Column(DateTime, nullable=True)


class Invoice(Base):
    """An invoice issued to a workspace by Stripe, mirrored from invoice.* webhook events.

    Amounts are integer minor units (cents). The hosted and PDF links are Stripe's own URLs.
    """
    __tablename__ = "invoices"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    subscription_id = Column(UUID(as_uuid=True), ForeignKey("subscriptions.id", ondelete="SET NULL"), nullable=True, index=True)
    stripe_invoice_id = Column(String(255), nullable=False)
    number = Column(String(100), nullable=True)
    status = Column(String(30), nullable=False)
    currency = Column(String(3), nullable=False)
    amount_due_cents = Column(Integer, nullable=False, default=0)
    amount_paid_cents = Column(Integer, nullable=False, default=0)
    period_start = Column(DateTime, nullable=True)
    period_end = Column(DateTime, nullable=True)
    issued_at = Column(DateTime, nullable=True)
    hosted_invoice_url = Column(String(500), nullable=True)
    invoice_pdf_url = Column(String(500), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (UniqueConstraint("stripe_invoice_id", name="uq_invoices_stripe_invoice_id"),)


class BillingWebhookEvent(Base):
    """One row per Stripe event id. The unique key makes a redelivered event a no-op."""
    __tablename__ = "billing_webhook_events"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    stripe_event_id = Column(String(255), nullable=False)
    event_type = Column(String(100), nullable=False)
    livemode = Column(Boolean, nullable=False, default=False)
    outcome = Column(String(60), nullable=False)
    received_at = Column(DateTime, server_default=func.now(), nullable=False, index=True)

    __table_args__ = (
        UniqueConstraint("stripe_event_id", name="uq_billing_webhook_events_stripe_event_id"),
    )


class APIKey(Base):
    """API Key for tenant"""
    __tablename__ = "api_keys"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)

    # Key
    key = Column(String(255), nullable=False, unique=True, index=True)
    key_hash = Column(String(255))

    # Details
    name = Column(String(255))
    permissions = Column(ARRAY(String), default=[])

    # Status
    is_active = Column(Boolean, default=True, index=True)
    last_used = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relationships
    user = relationship("User", back_populates="api_keys")

    __table_args__ = (
        Index('idx_api_key_active', 'is_active'),
    )


class AuditLog(Base):
    """Audit log for compliance"""
    __tablename__ = "audit_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)

    # Action
    action = Column(String(255), nullable=False)
    resource_type = Column(String(100))
    resource_id = Column(String(255))

    # Details
    changes = Column(JSONB, default={})
    ip_address = Column(String(50))
    user_agent = Column(Text)

    # Metadata
    created_at = Column(DateTime, server_default=func.now(), index=True)

    # Relationships
    user = relationship("User", back_populates="audit_logs")

    __table_args__ = (
        Index('idx_audit_tenant', 'tenant_id'),
        Index('idx_audit_created', 'created_at'),
    )


# ==================== Provider Connections ====================

class ProviderConnection(Base):
    """A workspace's connected account for an external provider. Secrets are encrypted at rest."""
    __tablename__ = "provider_connections"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    provider = Column(String(32), nullable=False)
    encrypted_credentials = Column(Text, nullable=False)
    mode = Column(String(16), nullable=True)

    last_tested_at = Column(DateTime, nullable=True)
    last_test_ok = Column(Boolean, nullable=True)
    last_test_message = Column(String(255), nullable=True)

    updated_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_id", "provider", name="uq_provider_connections_tenant_provider"),
    )


# ==================== Consent ====================

class ContactConsent(Base):
    """Append-only consent history for a contact and channel. The newest row decides the current state."""
    __tablename__ = "contact_consents"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    contact_id = Column(UUID(as_uuid=True), ForeignKey("contacts.id"), nullable=False)
    channel = Column(String(20), nullable=False)
    status = Column(String(20), nullable=False)
    source = Column(String(100), nullable=False)
    evidence = Column(String(500), nullable=True)
    recorded_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    recorded_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_contact_consents_contact_channel", "contact_id", "channel", "recorded_at"),
    )


# ==================== Background Jobs ====================

class BackgroundJob(Base):
    """A durable unit of background work. Workers claim due jobs with row locks and retry failures."""
    __tablename__ = "background_jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    kind = Column(String(100), nullable=False, index=True)
    payload = Column(JSONB, default={}, nullable=False)
    status = Column(String(20), nullable=False, default=JobStatusEnum.QUEUED)
    attempts = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=5)
    run_after = Column(DateTime, nullable=False)
    locked_by = Column(String(100), nullable=True)
    locked_until = Column(DateTime, nullable=True)
    idempotency_key = Column(String(255), nullable=False, unique=True)
    last_error = Column(String(500), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    completed_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_background_jobs_due", "status", "run_after"),
    )


# ==================== CRM Core (Phase 3) ====================

class LeadStatusEnum:
    NEW = "new"
    CONTACTED = "contacted"
    QUALIFIED = "qualified"
    UNQUALIFIED = "unqualified"
    CONVERTED = "converted"
    JUNK = "junk"
    ALL = (NEW, CONTACTED, QUALIFIED, UNQUALIFIED, CONVERTED, JUNK)


class DealStatusEnum:
    OPEN = "open"
    WON = "won"
    LOST = "lost"
    ALL = (OPEN, WON, LOST)


class TaskStatusEnum:
    OPEN = "open"
    DONE = "done"
    ALL = (OPEN, DONE)


class ActivityKindEnum:
    NOTE = "note"
    CALL = "call"
    EMAIL = "email"
    MEETING = "meeting"
    SYSTEM = "system"
    MANUAL = (NOTE, CALL, EMAIL, MEETING)


class Lead(Base):
    """A prospect that is not yet a contact. Converting a lead creates a contact."""
    __tablename__ = "leads"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    contact_id = Column(UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True, index=True)

    first_name = Column(String(100), nullable=False)
    last_name = Column(String(100))
    email = Column(String(255), index=True)
    phone = Column(String(20))
    company_name = Column(String(255))
    source = Column(String(100))

    status = Column(String(30), nullable=False, default=LeadStatusEnum.NEW, server_default=LeadStatusEnum.NEW, index=True)
    # score is the rule-based value; score_factors explains it. score_override is set by a person and wins when present.
    score = Column(Integer, nullable=False, default=0, server_default="0")
    score_override = Column(Integer, nullable=True)
    score_factors = Column(JSONB, nullable=False, default=list, server_default="[]")
    custom_fields = Column(JSONB, nullable=False, default=dict, server_default="{}")

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index('idx_lead_tenant_status', 'tenant_id', 'status'),
    )


class Pipeline(Base):
    """A sales pipeline. stages is an ordered list of {key, name, probability}."""
    __tablename__ = "pipelines"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    stages = Column(JSONB, nullable=False, default=list, server_default="[]")
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class Deal(Base):
    """An opportunity moving through a pipeline. Money is stored as NUMERIC(14, 2)."""
    __tablename__ = "deals"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    pipeline_id = Column(UUID(as_uuid=True), ForeignKey("pipelines.id"), nullable=False, index=True)
    contact_id = Column(UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True, index=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)

    title = Column(String(255), nullable=False)
    stage_key = Column(String(50), nullable=False, index=True)
    amount = Column(Numeric(14, 2), nullable=True)
    currency = Column(String(3), nullable=False, default="USD", server_default="USD")
    probability = Column(Integer, nullable=False, default=0, server_default="0")
    status = Column(String(10), nullable=False, default=DealStatusEnum.OPEN, server_default=DealStatusEnum.OPEN, index=True)
    lost_reason = Column(String(255), nullable=True)
    expected_close_date = Column(Date, nullable=True)
    stage_history = Column(JSONB, nullable=False, default=list, server_default="[]")
    closed_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index('idx_deal_tenant_status', 'tenant_id', 'status'),
    )


class Task(Base):
    """A to-do for a person, optionally linked to a contact, company or deal."""
    __tablename__ = "tasks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    assignee_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    contact_id = Column(UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True, index=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    deal_id = Column(UUID(as_uuid=True), ForeignKey("deals.id", ondelete="SET NULL"), nullable=True, index=True)

    title = Column(String(255), nullable=False)
    due_at = Column(DateTime, nullable=True, index=True)
    status = Column(String(10), nullable=False, default=TaskStatusEnum.OPEN, server_default=TaskStatusEnum.OPEN, index=True)
    completed_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class Activity(Base):
    """A timeline entry: a note, a logged call, email or meeting, or a system event."""
    __tablename__ = "activities"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    contact_id = Column(UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True, index=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    deal_id = Column(UUID(as_uuid=True), ForeignKey("deals.id", ondelete="SET NULL"), nullable=True, index=True)

    kind = Column(String(20), nullable=False, index=True)
    subject = Column(String(255), nullable=True)
    body = Column(Text, nullable=True)

    created_at = Column(DateTime, server_default=func.now(), index=True)


# ==================== Communications (Phase 4) ====================

class ConversationStatusEnum:
    OPEN = "open"
    CLOSED = "closed"
    ALL = (OPEN, CLOSED)


class ConversationPriorityEnum:
    NORMAL = "normal"
    HIGH = "high"
    ALL = (NORMAL, HIGH)


class MessageChannelEnum:
    SMS = "sms"
    EMAIL = "email"
    WHATSAPP = "whatsapp"
    # Outbound channels a contact can be reached on. A note is internal and never sent.
    OUTBOUND = (SMS, EMAIL, WHATSAPP)


class MessageDirectionEnum:
    INBOUND = "inbound"
    OUTBOUND = "outbound"
    NOTE = "note"
    ALL = (INBOUND, OUTBOUND, NOTE)


class MessageStatusEnum:
    QUEUED = "queued"
    SENT = "sent"
    DELIVERED = "delivered"
    READ = "read"
    FAILED = "failed"
    RECEIVED = "received"
    NOTE = "note"


class CampaignStatusEnum:
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    RUNNING = "running"
    PAUSED = "paused"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    ALL = (DRAFT, SCHEDULED, RUNNING, PAUSED, CANCELLED, COMPLETED)


class CampaignRecipientStatusEnum:
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    SKIPPED = "skipped"


class Conversation(Base):
    """One thread per contact and channel. Staff see it in the inbox and reply from it."""
    __tablename__ = "conversations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    contact_id = Column(UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False, index=True)
    assignee_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    channel = Column(String(20), nullable=False)
    status = Column(String(10), nullable=False, default=ConversationStatusEnum.OPEN, server_default=ConversationStatusEnum.OPEN, index=True)
    priority = Column(String(10), nullable=False, default=ConversationPriorityEnum.NORMAL, server_default=ConversationPriorityEnum.NORMAL)
    unread_count = Column(Integer, nullable=False, default=0, server_default="0")
    last_message_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    messages = relationship("Message", back_populates="conversation", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("tenant_id", "contact_id", "channel", name="uq_conversations_tenant_contact_channel"),
    )


class Message(Base):
    """A message or internal note. provider_message_id is unique, so a redelivered webhook stores nothing twice."""
    __tablename__ = "messages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    conversation_id = Column(UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    campaign_id = Column(UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True, index=True)
    author_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    direction = Column(String(10), nullable=False)
    channel = Column(String(20), nullable=False)
    status = Column(String(12), nullable=False)
    body = Column(Text, nullable=False)
    subject = Column(String(255), nullable=True)
    provider_message_id = Column(String(255), nullable=True, unique=True)
    error = Column(String(500), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), index=True)

    conversation = relationship("Conversation", back_populates="messages")


class Campaign(Base):
    """A one-off message to a segment of contacts. Audience is captured when scheduled and checked again at each send."""
    __tablename__ = "campaigns"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    name = Column(String(150), nullable=False)
    channel = Column(String(20), nullable=False)
    subject = Column(String(255), nullable=True)
    body = Column(Text, nullable=False)
    segment = Column(JSONB, nullable=False, default=dict, server_default="{}")
    # Tracking: the destination link and UTM parameters the builder appends to it.
    target_url = Column(String(500), nullable=True)
    utm_source = Column(String(100), nullable=True)
    utm_medium = Column(String(100), nullable=True)
    utm_campaign = Column(String(100), nullable=True)
    utm_content = Column(String(100), nullable=True)
    # Conversion goal: a reply from a recipient, or an appointment booked by one, after the campaign starts.
    goal_type = Column(String(20), nullable=True)
    goal_target = Column(Integer, nullable=True)
    status = Column(String(12), nullable=False, default=CampaignStatusEnum.DRAFT, server_default=CampaignStatusEnum.DRAFT, index=True)
    # Bumped on every schedule and resume, so each dispatch gets fresh job keys and an old one cannot duplicate sends.
    dispatch_epoch = Column(Integer, nullable=False, default=0, server_default="0")
    scheduled_at = Column(DateTime, nullable=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    recipients = relationship("CampaignRecipient", back_populates="campaign", cascade="all, delete-orphan")


class CampaignRecipient(Base):
    """One contact in a campaign's audience, with the outcome of its send."""
    __tablename__ = "campaign_recipients"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    campaign_id = Column(UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    contact_id = Column(UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(10), nullable=False, default=CampaignRecipientStatusEnum.PENDING, server_default=CampaignRecipientStatusEnum.PENDING, index=True)
    reason = Column(String(255), nullable=True)
    message_id = Column(UUID(as_uuid=True), ForeignKey("messages.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    campaign = relationship("Campaign", back_populates="recipients")

    __table_args__ = (
        UniqueConstraint("campaign_id", "contact_id", name="uq_campaign_recipients_campaign_contact"),
    )


class CampaignGoalEnum:
    REPLY = "reply"
    APPOINTMENT = "appointment"
    ALL = (REPLY, APPOINTMENT)


class MessageTemplate(Base):
    """A reusable message body that campaigns start from. Names are unique within a workspace."""
    __tablename__ = "message_templates"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    name = Column(String(150), nullable=False)
    channel = Column(String(20), nullable=False)
    subject = Column(String(255), nullable=True)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_message_templates_tenant_name"),
    )


# ==================== Third-party Integrations (Phase 10) ====================

class IntegrationStatusEnum:
    CONNECTED = "connected"
    # The provider rejected the saved authorization. The workspace must connect again.
    NEEDS_REAUTH = "needs_reauth"


class IntegrationConnection(Base):
    """A workspace's connection to one third-party provider. Secrets are sealed with the provider encryption key."""
    __tablename__ = "integration_connections"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    provider = Column(String(32), nullable=False)
    status = Column(String(20), nullable=False, default=IntegrationStatusEnum.CONNECTED)
    # Sealed JSON: OAuth tokens and the instance URL, or the incoming webhook URL.
    encrypted_secrets = Column(Text, nullable=False)
    external_account = Column(String(255), nullable=True)
    token_expires_at = Column(DateTime, nullable=True)
    # Notification destinations only: the event types they receive.
    settings = Column(JSONB, nullable=False, default={})
    last_synced_at = Column(DateTime, nullable=True)
    last_error = Column(String(500), nullable=True)
    connected_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_id", "provider", name="uq_integration_connections_tenant_provider"),
    )


class IntegrationExternalRef(Base):
    """Links a local record to its record in a CRM, so a sync updates the same remote record."""
    __tablename__ = "integration_external_refs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    provider = Column(String(32), nullable=False)
    entity_type = Column(String(32), nullable=False)
    local_id = Column(UUID(as_uuid=True), nullable=False)
    remote_id = Column(String(255), nullable=False)
    synced_at = Column(DateTime, nullable=False)
    # The remote record's modified time as of the last sync. A local change newer than this is pushed.
    remote_modified_at = Column(DateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "provider", "entity_type", "local_id",
            name="uq_integration_external_refs_local",
        ),
        Index("ix_integration_external_refs_remote", "tenant_id", "provider", "entity_type", "remote_id"),
    )


class OutboundWebhookEndpoint(Base):
    """A URL that receives signed event posts. The URL and signing secret are sealed."""
    __tablename__ = "outbound_webhook_endpoints"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    url_host = Column(String(255), nullable=False)
    encrypted_secrets = Column(Text, nullable=False)
    events = Column(ARRAY(String), nullable=False, default=[])
    is_active = Column(Boolean, nullable=False, default=True)
    created_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_outbound_webhook_endpoints_tenant_active", "tenant_id", "is_active"),
    )


class IntegrationDelivery(Base):
    """One event bound for one destination. The payload is frozen when the event happens."""
    __tablename__ = "integration_deliveries"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    # "webhook" with the endpoint id, or the notification provider key ("slack", "teams").
    destination_kind = Column(String(20), nullable=False)
    destination_id = Column(String(64), nullable=False)
    event_id = Column(UUID(as_uuid=True), nullable=False)
    event_type = Column(String(64), nullable=False)
    payload = Column(JSONB, nullable=False)
    status = Column(String(20), nullable=False, default="pending")
    attempts = Column(Integer, nullable=False, default=0)
    response_status = Column(Integer, nullable=True)
    last_error = Column(String(500), nullable=True)
    idempotency_key = Column(String(255), nullable=False, unique=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False, index=True)
    delivered_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_integration_deliveries_destination", "tenant_id", "destination_kind", "destination_id", "created_at"),
    )
# ==================== Platform Administration ====================

class PlatformAuditLog(Base):
    """One row per state-changing action taken from the platform admin console or the platform CLI.

    Tenant audit_logs stay tenant-scoped. This table holds the platform side: who acted, on what, and what changed.
    """
    __tablename__ = "platform_audit_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    actor_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    action = Column(String(100), nullable=False, index=True)
    target_type = Column(String(50), nullable=False)
    target_id = Column(String(255), nullable=False)
    # The tenant the action concerns, when there is one. Kept after the tenant is deleted as a null reference.
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True, index=True)
    changes = Column(JSONB, nullable=False, default=dict)
    ip_address = Column(String(50), nullable=True)
    user_agent = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False, index=True)


class SystemLog(Base):
    """A persisted operational event: a refused request from a suspended tenant, a backup report, and similar."""
    __tablename__ = "system_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    level = Column(String(10), nullable=False, index=True)
    component = Column(String(50), nullable=False, index=True)
    message = Column(Text, nullable=False)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True, index=True)
    details = Column(JSONB, nullable=False, default=dict)
    created_at = Column(DateTime, server_default=func.now(), nullable=False, index=True)


class Plan(Base):
    """A plan in the catalogue. Tenants reference a plan by its code. Plans are deactivated, never deleted."""
    __tablename__ = "plans"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code = Column(String(50), nullable=False, unique=True, index=True)
    name = Column(String(100), nullable=False)
    # Null means the plan is priced by contract and has no list price.
    monthly_price_cents = Column(Integer, nullable=True)
    currency = Column(String(3), nullable=False, default="USD")
    calls_per_month = Column(Integer, nullable=False)
    sms_per_month = Column(Integer, nullable=False)
    max_seats = Column(Integer, nullable=False)
    is_active = Column(Boolean, nullable=False, default=True, server_default="true", index=True)
    sort_order = Column(Integer, nullable=False, default=0, server_default="0")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)


class FeatureFlag(Base):
    """A platform feature flag. is_enabled is the global value; overrides change it for one tenant."""
    __tablename__ = "feature_flags"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    key = Column(String(64), nullable=False, unique=True, index=True)
    description = Column(String(500), nullable=False, default="", server_default="")
    is_enabled = Column(Boolean, nullable=False, default=False, server_default="false")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    overrides = relationship("FeatureFlagOverride", back_populates="flag", cascade="all, delete-orphan")


class FeatureFlagOverride(Base):
    """A per-tenant value for one feature flag. Removing the row returns the tenant to the global value."""
    __tablename__ = "feature_flag_overrides"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    flag_id = Column(UUID(as_uuid=True), ForeignKey("feature_flags.id", ondelete="CASCADE"), nullable=False, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    is_enabled = Column(Boolean, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    flag = relationship("FeatureFlag", back_populates="overrides")

    __table_args__ = (
        UniqueConstraint("flag_id", "tenant_id", name="uq_feature_flag_override"),
    )


class BackupRun(Base):
    """One backup job's result, reported by the job itself. The app does not run backups."""
    __tablename__ = "backup_runs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    kind = Column(String(20), nullable=False, index=True)
    status = Column(String(20), nullable=False, index=True)
    started_at = Column(DateTime, nullable=False, index=True)
    finished_at = Column(DateTime, nullable=False)
    size_bytes = Column(BigInteger, nullable=True)
    location = Column(String(500), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False, index=True)
# ==================== AI Copilot (Phase 6) ====================

class CopilotCallStatusEnum:
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REFUSED = "refused"
    # Attempts that reached the provider or were reserved against the daily limit.
    COUNTED = (PENDING, SUCCEEDED, FAILED)


class CopilotCall(Base):
    """One copilot AI attempt, kept as metadata only. No prompt or output text is stored."""
    __tablename__ = "copilot_calls"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)

    feature = Column(String(40), nullable=False)
    subject_type = Column(String(20), nullable=False)
    subject_id = Column(UUID(as_uuid=True), nullable=True)
    channel = Column(String(20), nullable=True)

    status = Column(String(12), nullable=False, index=True)
    error_code = Column(String(60), nullable=True)
    model = Column(String(100), nullable=True)
    # Count of redacted items per kind, for example {"EMAIL": 1, "PERSON": 2}. Values are never stored.
    redactions = Column(JSONB, nullable=False, default=dict, server_default="{}")
    prompt_characters = Column(Integer, nullable=False, default=0, server_default="0")
    output_characters = Column(Integer, nullable=False, default=0, server_default="0")

    created_at = Column(DateTime, server_default=func.now(), index=True)
    completed_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index('idx_copilot_calls_tenant_created', 'tenant_id', 'created_at'),
    )


class CopilotTenantLimit(Base):
    """A workspace's own daily copilot limit. Without a row, the platform default applies."""
    __tablename__ = "copilot_tenant_limits"

    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), primary_key=True)
    daily_limit = Column(Integer, nullable=False)
    updated_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
class Device(Base):
    """A phone or tablet registered for push notifications.

    The push token is stored sealed with the provider key, so a database dump does not expose it. Lookups use a
    SHA-256 hash of the token, which lets the same token always map to one row.
    """
    __tablename__ = "devices"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    platform = Column(String(20), nullable=False)
    token_hash = Column(String(64), nullable=False)
    sealed_token = Column(Text, nullable=False)
    created_at = Column(DateTime, server_default=func.now())
    last_seen_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_devices_token_hash"),
    )
