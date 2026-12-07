"""Application settings.

Values come from environment variables or the backend .env file. The defaults
fail closed: ENVIRONMENT is production unless set, and credentials have no
defaults, so a missing DATABASE_URL or SECRET_KEY stops startup instead of
falling back to a shared value. Production-grade checks run on every start.
"""

from typing import Literal

from cryptography.fernet import Fernet
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER_SECRET_KEYS = frozenset(
    {"dev_secret_key_change_in_production_to_a_secure_random_string"}
)
PLACEHOLDER_DATABASE_PASSWORDS = ("dev_password_change_in_prod",)
MIN_SECRET_KEY_LENGTH = 32

# Host names the TrustedHost middleware accepts when ALLOWED_HOSTS is not set.
DEFAULT_ALLOWED_HOSTS = {
    "production": ["voicedesk.ai", "*.voicedesk.ai"],
    "staging": ["voicedesk.ai", "*.voicedesk.ai"],
    "development": ["localhost", "127.0.0.1"],
    "test": ["voicedesk.ai", "*.voicedesk.ai"],
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=True, extra="ignore")

    # Application
    APP_NAME: str = "VoiceDesk AI"
    APP_VERSION: str = "1.0.0"
    ENVIRONMENT: Literal["production", "staging", "development", "test"] = "production"

    # Database (required, no default credentials)
    DATABASE_URL: str

    # Redis
    REDIS_URL: str = "redis://localhost:6379"

    # JWT & Security (SECRET_KEY is required)
    SECRET_KEY: str

    # Encrypts provider credentials that workspaces save in Settings > Providers.
    # Required. Generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    # Losing this key makes every saved provider credential unreadable.
    PROVIDER_ENCRYPTION_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Links in account emails (reset, verify, invite) point at the web app.
    FRONTEND_URL: str = "http://localhost:3000"
    # Per-process request limits on sensitive endpoints. Tests turn these off unless they test limits.
    RATE_LIMIT_ENABLED: bool = True
    # CRM modules (companies, leads, pipelines, deals, tasks, activities, contact tools) ship
    # behind this flag and are off until a workspace owner's rollout enables them.
    CRM_MODULE_ENABLED: bool = False
    # Messaging (SMS, email, WhatsApp, inbox, campaigns) ships behind this flag, off until enabled.
    MESSAGING_MODULE_ENABLED: bool = False
    # Platform admins (role super_admin) must have two-factor authentication enabled before the platform console answers them.
    PLATFORM_ADMIN_REQUIRE_MFA: bool = True
    # Bearer token that backup jobs present when they report a run. Empty disables the report endpoint.
    BACKUP_REPORT_TOKEN: str = ""
    # The last successful backup of each kind must be newer than this, or the console reports backups as stale.
    BACKUP_MAX_AGE_HOURS: int = 26
    # Workflow automation (rules that run on events and schedules). Off until enabled. When off, no rule fires.
    AUTOMATIONS_MODULE_ENABLED: bool = False
    # Most messages one contact may receive in 24 hours across all campaigns and replies.
    MESSAGE_FREQUENCY_CAP_PER_DAY: int = 3
    # Kill switch for AI-drafted campaign content. Off by default; drafts are never sent automatically.
    AI_FEATURES_ENABLED: bool = False
    # AI copilot (next-best-action, call summaries, reply drafts). Ships off until a workspace rollout enables it.
    COPILOT_MODULE_ENABLED: bool = False
    # Copilot AI attempts a workspace may make in 24 hours when it has no override. 0 disables copilot calls.
    COPILOT_DAILY_LIMIT_PER_TENANT: int = Field(default=200, ge=0, le=10000)
    # Shared secret the email provider signs inbound mail with (HMAC-SHA256 over the raw body).
    EMAIL_INBOUND_SECRET: str = ""
    # Domain whose local part is the workspace slug, e.g. acme@inbound.example.com.
    EMAIL_INBOUND_DOMAIN: str = ""

    # Third-party integrations (calendars, Slack and Teams, Salesforce and HubSpot, outbound
    # webhooks) ship behind this flag, off until enabled.
    INTEGRATIONS_MODULE_ENABLED: bool = False
    # OAuth apps registered by the platform operator. Each workspace authorizes its own account
    # against these apps. The redirect URI is PUBLIC_BASE_URL + /api/v1/integrations/oauth/callback.
    GOOGLE_OAUTH_CLIENT_ID: str = ""
    GOOGLE_OAUTH_CLIENT_SECRET: str = ""
    MICROSOFT_OAUTH_CLIENT_ID: str = ""
    MICROSOFT_OAUTH_CLIENT_SECRET: str = ""
    # "common" accepts work and personal Microsoft accounts. Use a tenant ID to restrict sign-in.
    MICROSOFT_OAUTH_TENANT: str = "common"
    SALESFORCE_OAUTH_CLIENT_ID: str = ""
    SALESFORCE_OAUTH_CLIENT_SECRET: str = ""
    # https://login.salesforce.com for production orgs, https://test.salesforce.com for sandboxes.
    SALESFORCE_LOGIN_URL: str = "https://login.salesforce.com"
    HUBSPOT_OAUTH_CLIENT_ID: str = ""
    HUBSPOT_OAUTH_CLIENT_SECRET: str = ""
    # Firebase Cloud Messaging (HTTP v1) for mobile push notifications. Both values are needed before any push is
    # sent. Without them devices can still register, but a test push answers 503 instead of reporting a delivery.
    FCM_PROJECT_ID: str = ""
    # Path to the Google service-account JSON that holds the Firebase Cloud Messaging sender role.
    FCM_SERVICE_ACCOUNT_FILE: str = ""

    # Public origin that Twilio reaches (for example https://voice.example.com). Webhook
    # signatures are checked against this origin, so it must match what Twilio calls.
    # Required before any call can be placed or received.
    PUBLIC_BASE_URL: str | None = None

    # Network policy
    ALLOWED_HOSTS: list[str] = []
    CORS_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://localhost:8000",
    ]

    # Platform-level provider keys. No service reads these any more: each workspace connects
    # its own accounts in Settings > Providers. Kept for compatibility with existing .env files.
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4-turbo-preview"
    OPENAI_EMBEDDING_MODEL: str = "text-embedding-3-small"

    ELEVENLABS_API_KEY: str = ""
    ELEVENLABS_VOICE_ID: str = "21m00Tcm4TlvDq8ikWAM"  # Rachel

    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_PHONE_NUMBER: str = ""

    # Platform billing account: VoiceDesk charges its workspaces through this Stripe account.
    # Test mode uses sk_test_ and pk_test_ keys. The placeholders below disable billing until real values are set.
    STRIPE_SECRET_KEY: str = "sk_test_"
    STRIPE_PUBLISHABLE_KEY: str = "pk_test_"
    # Signing secret of the webhook endpoint (whsec_...). Without it the webhook answers 503.
    STRIPE_WEBHOOK_SECRET: str = ""
    # Price ids (price_...) for each paid plan. Starter is free and has no price.
    STRIPE_PRICE_PROFESSIONAL: str = ""
    STRIPE_PRICE_BUSINESS: str = ""
    STRIPE_PRICE_ENTERPRISE: str = ""

    # Email
    SMTP_SERVER: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""

    # Celery
    CELERY_BROKER_URL: str = REDIS_URL
    CELERY_RESULT_BACKEND: str = REDIS_URL

    # Storage
    UPLOAD_DIR: str = "uploads"
    MAX_FILE_SIZE: int = 50 * 1024 * 1024  # 50MB
    ALLOWED_EXTENSIONS: set = {"pdf", "docx", "txt", "csv", "xlsx"}

    @field_validator("DATABASE_URL")
    @classmethod
    def _reject_placeholder_database_password(cls, value: str) -> str:
        if any(placeholder in value for placeholder in PLACEHOLDER_DATABASE_PASSWORDS):
            raise ValueError("DATABASE_URL contains a placeholder password; set a real credential")
        return value

    @model_validator(mode="after")
    def _enforce_security_policy(self) -> "Settings":
        if self.SECRET_KEY in PLACEHOLDER_SECRET_KEYS or len(self.SECRET_KEY) < MIN_SECRET_KEY_LENGTH:
            raise ValueError(
                f"SECRET_KEY must be at least {MIN_SECRET_KEY_LENGTH} characters "
                "and must not be a placeholder value"
            )
        if any(origin.strip() == "*" for origin in self.CORS_ORIGINS):
            raise ValueError("CORS_ORIGINS must list explicit origins; a wildcard is not allowed")
        if self.BACKUP_REPORT_TOKEN and len(self.BACKUP_REPORT_TOKEN) < MIN_SECRET_KEY_LENGTH:
            raise ValueError(
                f"BACKUP_REPORT_TOKEN must be at least {MIN_SECRET_KEY_LENGTH} characters when set"
            )
        if self.BACKUP_MAX_AGE_HOURS < 1:
            raise ValueError("BACKUP_MAX_AGE_HOURS must be at least 1")
        try:
            Fernet(self.PROVIDER_ENCRYPTION_KEY.encode("ascii"))
        except (ValueError, TypeError) as exc:
            raise ValueError(
                "PROVIDER_ENCRYPTION_KEY must be a Fernet key from Fernet.generate_key()"
            ) from exc
        if self.PUBLIC_BASE_URL is not None:
            base = self.PUBLIC_BASE_URL.strip()
            if not base.startswith(("https://", "http://")) or base.endswith("/"):
                raise ValueError("PUBLIC_BASE_URL must be an origin such as https://voice.example.com, without a trailing slash")
            if self.ENVIRONMENT == "production" and not base.startswith("https://"):
                raise ValueError("PUBLIC_BASE_URL must use https in production")
            self.PUBLIC_BASE_URL = base
        if not self.ALLOWED_HOSTS:
            self.ALLOWED_HOSTS = list(DEFAULT_ALLOWED_HOSTS[self.ENVIRONMENT])
        return self

    @property
    def DEBUG(self) -> bool:
        """Developer conveniences such as auto-reload. Security controls never read this."""
        return self.ENVIRONMENT == "development"


settings = Settings()
