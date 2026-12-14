"""Sign in with Google. The client ID and secret are entered by a platform administrator and stored encrypted.

The consent request carries a signed, short-lived `state` value that binds the callback to the browser
that started the sign-in, so a forged or replayed callback is refused. Google must assert the email is
verified before an account is created or signed into.
"""

from __future__ import annotations

import logging
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlencode
from uuid import UUID

import httpx
import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.models import PlanEnum, PlatformSetting, RoleEnum, Tenant, TenantEnum, User
from app.security.secret_box import SecretBoxError, get_secret_box
from app.security.security import hash_password
from app.services.clock import utc_now
from app.services.provider_errors import ProviderNotConfiguredError

logger = logging.getLogger(__name__)

SETTING_KEY = "google_oauth"
AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
SCOPES = "openid email profile"
STATE_TYPE = "google_oauth_state"
TARGET_WEB = "web"
TARGET_MOBILE = "mobile"
TARGETS = (TARGET_WEB, TARGET_MOBILE)
# The mobile app listens for this custom URL scheme. It is fixed here, never taken from a request,
# so a sign-in can only ever return to the app itself.
MOBILE_RETURN_URL = "voicedesk://google-sign-in"
STATE_LIFETIME = timedelta(minutes=10)
REQUEST_TIMEOUT_SECONDS = 10.0
CALLBACK_PATH = "/api/v1/auth/google/callback"


class GoogleOAuthNotConfiguredError(ProviderNotConfiguredError):
    """Google sign-in has no client ID and secret yet, or the public address it needs is missing."""


class GoogleOAuthError(Exception):
    """Google refused the sign-in or returned something that cannot be trusted. The message is safe to show."""


@dataclass(frozen=True)
class GoogleConfig:
    client_id: str
    client_secret: str


@dataclass(frozen=True)
class GoogleProfile:
    subject: str
    email: str
    first_name: str | None
    last_name: str | None


async def load_config(db: AsyncSession) -> GoogleConfig | None:
    row = (await db.execute(select(PlatformSetting).where(PlatformSetting.key == SETTING_KEY))).scalar_one_or_none()
    if row is None:
        return None
    try:
        values = get_secret_box().open(row.value_encrypted)
    except SecretBoxError as exc:
        logger.error("Stored Google sign-in credentials cannot be opened with the current encryption key")
        raise GoogleOAuthNotConfiguredError(
            "The saved Google sign-in credentials cannot be read. A platform administrator must enter them again."
        ) from exc
    return GoogleConfig(client_id=values["client_id"], client_secret=values["client_secret"])


async def save_config(db: AsyncSession, client_id: str, client_secret: str, updated_by: UUID) -> None:
    token = get_secret_box().seal({"client_id": client_id, "client_secret": client_secret})
    row = (await db.execute(select(PlatformSetting).where(PlatformSetting.key == SETTING_KEY))).scalar_one_or_none()
    if row is None:
        row = PlatformSetting(key=SETTING_KEY, value_encrypted=token, updated_by=updated_by)
        db.add(row)
    else:
        row.value_encrypted = token
        row.updated_by = updated_by
    await db.flush()


def redirect_uri() -> str:
    if not settings.PUBLIC_BASE_URL:
        raise GoogleOAuthNotConfiguredError(
            "PUBLIC_BASE_URL is not configured. Google sign-in needs a public address for its callback."
        )
    return f"{settings.PUBLIC_BASE_URL}{CALLBACK_PATH}"


def create_state(target: str = TARGET_WEB) -> str:
    """A signed token that binds the callback to this sign-in. The nonce makes each state unique.

    [target] records where the browser returns: the web app or the mobile app.
    """
    if target not in TARGETS:
        raise ValueError(f"Unknown Google sign-in target: {target}")
    now = utc_now()
    claims = {
        "type": STATE_TYPE,
        "target": target,
        "nonce": secrets.token_urlsafe(16),
        "iat": now,
        "exp": now + STATE_LIFETIME,
    }
    return jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def verify_state(state: str) -> str:
    """Check the state value and return its target. Raises GoogleOAuthError when it is not ours or has expired."""
    try:
        payload = jwt.decode(state, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except jwt.InvalidTokenError as exc:
        raise GoogleOAuthError("The Google sign-in link has expired. Please try again.") from exc
    if payload.get("type") != STATE_TYPE:
        raise GoogleOAuthError("The Google sign-in could not be verified. Please try again.")
    target = payload.get("target", TARGET_WEB)
    return target if target in TARGETS else TARGET_WEB


def return_base(target: str, web_base: str) -> str:
    """Where the browser goes after a sign-in: the app's own URL scheme for mobile, the web app otherwise."""
    return MOBILE_RETURN_URL if target == TARGET_MOBILE else f"{web_base}/auth/google/complete"


def authorization_url(config: GoogleConfig, state: str) -> str:
    query = urlencode(
        {
            "client_id": config.client_id,
            "redirect_uri": redirect_uri(),
            "response_type": "code",
            "scope": SCOPES,
            "state": state,
            "prompt": "select_account",
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


async def fetch_profile(config: GoogleConfig, code: str) -> GoogleProfile:
    """Exchange the authorization code and read the signed-in Google account. Refuses unverified emails."""
    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
            token_response = await client.post(
                TOKEN_URL,
                data={
                    "code": code,
                    "client_id": config.client_id,
                    "client_secret": config.client_secret,
                    "redirect_uri": redirect_uri(),
                    "grant_type": "authorization_code",
                },
            )
            if token_response.status_code != 200:
                logger.warning("Google token exchange failed with status %s", token_response.status_code)
                raise GoogleOAuthError("Google did not accept the sign-in. Please try again.")
            access_token = token_response.json().get("access_token")
            if not access_token:
                raise GoogleOAuthError("Google did not accept the sign-in. Please try again.")
            info_response = await client.get(USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"})
            if info_response.status_code != 200:
                raise GoogleOAuthError("Google did not return your account details. Please try again.")
            info = info_response.json()
    except httpx.HTTPError as exc:
        logger.warning("Google sign-in could not reach Google: %s", type(exc).__name__)
        raise GoogleOAuthError("Google could not be reached. Please try again.") from exc

    email = str(info.get("email") or "").strip().lower()
    subject = str(info.get("sub") or "")
    if not subject or not email:
        raise GoogleOAuthError("Google did not return an email address for this account.")
    if info.get("email_verified") is not True:
        raise GoogleOAuthError("Verify your email address with Google before signing in.")
    return GoogleProfile(
        subject=subject,
        email=email,
        first_name=(info.get("given_name") or None),
        last_name=(info.get("family_name") or None),
    )


def redirect_fragment(access_token: str, refresh_token: str, expires_in: int) -> str:
    """Tokens go in the URL fragment: browsers never send it to a server, so it stays out of logs."""
    return urlencode(
        {"access_token": access_token, "refresh_token": refresh_token, "expires_in": expires_in}
    )


def new_random_password_hash() -> str:
    """Google accounts sign in with Google. Their password hash is a random value nobody knows."""
    return hash_password(secrets.token_urlsafe(48))


def _slug_base(profile: GoogleProfile) -> str:
    local = profile.email.split("@", 1)[0]
    slug = re.sub(r"[^a-z0-9]+", "-", local.lower()).strip("-")
    return (slug or "workspace")[:40]


async def resolve_user(db: AsyncSession, profile: GoogleProfile) -> tuple[User, bool]:
    """The account a verified Google sign-in belongs to. Returns (user, created).

    An existing account signs in only when its email is verified and it does not use two-factor sign-in:
    Google sign-in cannot supply a second factor, so those accounts must use their password and code.
    An unknown email creates a new workspace, the same way email registration does.
    """
    existing = (await db.execute(select(User).where(User.email == profile.email))).scalar_one_or_none()
    if existing is not None:
        if not existing.is_active:
            raise GoogleOAuthError("This account is inactive.")
        if existing.two_factor_enabled:
            raise GoogleOAuthError("This account uses two-factor sign-in. Sign in with your password and code.")
        if not existing.email_verified:
            raise GoogleOAuthError("Verify this email address before signing in with Google.")
        tenant = await db.get(Tenant, existing.tenant_id)
        if tenant is None or not tenant.is_active:
            raise GoogleOAuthError("This workspace is inactive.")
        return existing, False

    slug = f"{_slug_base(profile)}-{secrets.token_hex(3)}"
    while (await db.execute(select(Tenant.id).where(Tenant.slug == slug))).first() is not None:
        slug = f"{_slug_base(profile)}-{secrets.token_hex(3)}"
    tenant = Tenant(
        name=f"{profile.first_name or profile.email.split('@', 1)[0]}'s workspace",
        slug=slug,
        email=profile.email,
        type=TenantEnum.SMALL_BUSINESS,
        plan=PlanEnum.STARTER,
    )
    db.add(tenant)
    await db.flush()
    user = User(
        tenant_id=tenant.id,
        email=profile.email,
        password_hash=new_random_password_hash(),
        first_name=profile.first_name,
        last_name=profile.last_name,
        role=RoleEnum.TENANT_OWNER,
        email_verified=True,
    )
    db.add(user)
    await db.flush()
    return user, True
