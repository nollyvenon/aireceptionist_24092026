from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from typing import Any, Optional, List, Dict
from datetime import datetime, timezone
from uuid import UUID


# ==================== Auth Schemas ====================

class UserBase(BaseModel):
    email: EmailStr
    first_name: Optional[str] = None
    last_name: Optional[str] = None


# bcrypt uses only the first 72 bytes of a password and ignores the rest, so longer
# passwords are refused at registration rather than silently truncated.
PASSWORD_MAX_BYTES = 72


class UserRegister(UserBase):
    password: str = Field(min_length=8)
    tenant_name: str
    tenant_slug: str

    @field_validator("password")
    @classmethod
    def validate_password(cls, v):
        if len(v.encode("utf-8")) > PASSWORD_MAX_BYTES:
            raise ValueError(f"Password must be at most {PASSWORD_MAX_BYTES} bytes")
        if not any(c.isupper() for c in v):
            raise ValueError("Password must contain uppercase letter")
        if not any(c.isdigit() for c in v):
            raise ValueError("Password must contain digit")
        return v


class UserLogin(BaseModel):
    email: EmailStr
    password: str
    # Required only when the account has two-factor authentication on.
    mfa_code: Optional[str] = Field(default=None, min_length=6, max_length=6)


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class UserResponse(UserBase):
    id: UUID
    role: str
    is_active: bool
    email_verified: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: Optional[str] = None
    token_type: str = "bearer"
    expires_in: int


# ==================== Tenant Schemas ====================

class TenantCreate(BaseModel):
    name: str
    slug: str
    email: EmailStr
    phone: Optional[str] = None
    industry: Optional[str] = None
    timezone: str = "UTC"
    type: str = "small_business"


class TenantUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    industry: Optional[str] = None
    timezone: Optional[str] = None
    website: Optional[str] = None
    logo_url: Optional[str] = None


class TenantResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    email: str
    plan: str
    type: str
    industry: Optional[str]
    is_active: bool
    is_verified: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ==================== Call Schemas ====================

class CallCreate(BaseModel):
    from_number: str
    to_number: str
    direction: str


class CallUpdate(BaseModel):
    status: Optional[str] = None
    transcript: Optional[str] = None
    summary: Optional[str] = None
    sentiment: Optional[str] = None
    call_outcome: Optional[str] = None


class CallResponse(BaseModel):
    id: UUID
    from_number: str
    to_number: str
    direction: str
    status: str
    duration_seconds: int
    transcript: Optional[str]
    summary: Optional[str]
    sentiment: Optional[str]
    lead_score: Optional[float]
    appointment_scheduled: bool
    started_at: Optional[datetime]
    ended_at: Optional[datetime]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CallListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[CallResponse]


# ==================== Contact Schemas ====================

class ContactCreate(BaseModel):
    first_name: str
    last_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    job_title: Optional[str] = None
    company_id: Optional[UUID] = None
    # Tags drive campaign segments, so they are accepted when a contact is created as well as on update.
    tags: List[str] = Field(default_factory=list)


class ContactUpdate(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    job_title: Optional[str] = None
    lead_status: Optional[str] = None
    lead_score: Optional[float] = None
    tags: Optional[List[str]] = None
    company_id: Optional[UUID] = None
    custom_fields: Optional[Dict[str, Any]] = None


class ContactResponse(BaseModel):
    id: UUID
    first_name: str
    last_name: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    job_title: Optional[str]
    lead_status: Optional[str]
    lead_score: float
    tags: List[str]
    company_id: Optional[UUID] = None
    custom_fields: Optional[Dict[str, Any]] = None
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ContactListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[ContactResponse]


# ==================== Appointment Schemas ====================

def _as_naive_utc(value: Optional[datetime]) -> Optional[datetime]:
    """Appointment columns store naive UTC. A time sent with an offset (for example ...Z) is converted to UTC first."""
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


class AppointmentCreate(BaseModel):
    contact_id: UUID
    title: str
    start_time: datetime
    end_time: datetime
    timezone: str = "UTC"
    description: Optional[str] = None
    assigned_to: Optional[str] = None

    @field_validator("start_time", "end_time")
    @classmethod
    def _store_as_naive_utc(cls, value: datetime) -> datetime:
        return _as_naive_utc(value)


class AppointmentUpdate(BaseModel):
    title: Optional[str] = None
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    status: Optional[str] = None
    description: Optional[str] = None

    @field_validator("start_time", "end_time")
    @classmethod
    def _store_as_naive_utc(cls, value: Optional[datetime]) -> Optional[datetime]:
        return _as_naive_utc(value)


class AppointmentResponse(BaseModel):
    id: UUID
    contact_id: UUID
    title: str
    start_time: datetime
    end_time: datetime
    status: str
    timezone: str
    assigned_to: Optional[str]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AppointmentListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[AppointmentResponse]


# ==================== AI Agent Schemas ====================

class AIAgentCreate(BaseModel):
    name: str
    description: Optional[str] = None
    voice_id: str = "21m00Tcm4TlvDq8ikWAM"
    system_prompt: Optional[str] = None
    greeting: Optional[str] = None
    closing_message: Optional[str] = None


class AIAgentUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    voice_id: Optional[str] = None
    voice_speed: Optional[float] = None
    system_prompt: Optional[str] = None
    greeting: Optional[str] = None
    closing_message: Optional[str] = None
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None
    can_book_appointments: Optional[bool] = None
    can_transfer_calls: Optional[bool] = None
    can_qualify_leads: Optional[bool] = None


class AIAgentResponse(BaseModel):
    id: UUID
    name: str
    description: Optional[str]
    voice_id: str
    voice_speed: float
    temperature: float
    max_tokens: int
    is_active: bool
    is_trained: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ==================== Phone Number Schemas ====================

class PhoneNumberCreate(BaseModel):
    number: str
    country: Optional[str] = None
    ai_agent_id: Optional[UUID] = None
    forwarding_number: Optional[str] = None


class PhoneNumberResponse(BaseModel):
    id: UUID
    number: str
    country: Optional[str]
    provider: str
    is_verified: bool
    is_active: bool
    ai_agent_id: Optional[UUID]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ==================== Knowledge Base Schemas ====================

class KnowledgeBaseDocCreate(BaseModel):
    title: str
    content: Optional[str] = None
    source_url: Optional[str] = None
    document_type: str
    ai_agent_id: Optional[UUID] = None
    tags: Optional[List[str]] = None


class KnowledgeBaseDocResponse(BaseModel):
    id: UUID
    title: str
    document_type: str
    source_url: Optional[str]
    is_indexed: bool
    tags: List[str]
    ai_agent_id: Optional[UUID] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class KnowledgeBaseDocListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[KnowledgeBaseDocResponse]


# ==================== Analytics Schemas ====================

class AnalyticsMetrics(BaseModel):
    total_calls: int
    answered_calls: int
    missed_calls: int
    average_call_duration: float
    appointments_booked: int
    leads_qualified: int
    conversion_rate: float
    sentiment_scores: Dict[str, float]


class CallAnalytics(BaseModel):
    date: str
    total_calls: int
    answered: int
    missed: int
    transferred: int
    average_duration: float
    peak_hour: int


# ==================== Error Response ====================

class ErrorResponse(BaseModel):
    detail: str
    code: Optional[str] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


# ==================== Pagination ====================

class PaginationParams(BaseModel):
    page: int = 1
    page_size: int = 20
    sort_by: Optional[str] = None
    sort_order: str = "desc"

    @field_validator("page")
    @classmethod
    def validate_page(cls, v):
        if v < 1:
            raise ValueError("Page must be >= 1")
        return v

    @field_validator("page_size")
    @classmethod
    def validate_page_size(cls, v):
        if v < 1 or v > 100:
            raise ValueError("Page size must be between 1 and 100")
        return v
