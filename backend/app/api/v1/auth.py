import logging
from datetime import timedelta
from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Query, Request, Response, status, Depends
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.models import PlanEnum, RoleEnum, Tenant, TenantEnum, User
from app.schemas.schemas import (
    RefreshTokenRequest, TokenResponse, UserLogin, UserRegister, UserResponse
)
from app.api.v1.account import verify_login_code
from app.security.audit import record_audit
from app.services import google_oauth
from app.security.security import (
    REFRESH_TOKEN_TYPE,
    create_access_token,
    create_refresh_token,
    credentials_exception,
    decode_token,
    get_current_user,
    hash_password,
    load_active_user,
    require_current_session,
    session_claims,
    verify_password,
)
from app.services.clock import utc_now

router = APIRouter(prefix="/auth", tags=["Authentication"])
logger = logging.getLogger(__name__)

MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15


def _access_expires_in() -> int:
    return settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60


@router.post("/register", response_model=TokenResponse)
async def register(data: UserRegister, db: AsyncSession = Depends(get_db)):
    """Register new user and create tenant"""

    # Check if user already exists
    result = await db.execute(select(User).where(User.email == data.email))
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )

    # Check if tenant slug already exists
    result = await db.execute(select(Tenant).where(Tenant.slug == data.tenant_slug))
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tenant slug already taken"
        )

    try:
        # Create tenant
        tenant = Tenant(
            name=data.tenant_name,
            slug=data.tenant_slug,
            email=data.email,
            type=TenantEnum.SMALL_BUSINESS,
            plan=PlanEnum.STARTER,
        )
        db.add(tenant)
        await db.flush()

        # Create user
        user = User(
            tenant_id=tenant.id,
            email=data.email,
            password_hash=hash_password(data.password),
            first_name=data.first_name,
            last_name=data.last_name,
            role=RoleEnum.TENANT_OWNER,
            email_verified=False,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)

        # Create tokens
        access_token = create_access_token(data=session_claims(user))
        refresh_token = create_refresh_token(data=session_claims(user))

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=_access_expires_in(),
        )

    except Exception:
        await db.rollback()
        # Full detail stays in the server log. The client gets a generic message.
        logger.exception("Registration failed for tenant slug %s", data.tenant_slug)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Registration failed. Please try again."
        )


def _invalid_login() -> HTTPException:
    """The one response for a wrong password, an unknown email and a locked account alike."""
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid email or password",
        headers={"WWW-Authenticate": "Bearer"},
    )


@router.post("/login", response_model=TokenResponse)
async def login(data: UserLogin, db: AsyncSession = Depends(get_db)):
    """Login with email and password. Repeated failures lock the account for a short time."""

    # Find user
    result = await db.execute(select(User).where(User.email == data.email))
    user = result.scalar_one_or_none()
    now = utc_now()

    if user is not None and user.locked_until is not None and user.locked_until > now:
        logger.warning("Login refused: account is locked (user %s)", user.id)
        raise _invalid_login()

    if not user or not verify_password(data.password, user.password_hash):
        if user is not None:
            user.login_attempts = (user.login_attempts or 0) + 1
            if user.login_attempts >= MAX_FAILED_LOGINS:
                user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
                user.login_attempts = 0
                logger.warning("Account locked after repeated failed logins (user %s)", user.id)
            await db.commit()
        raise _invalid_login()

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive"
        )

    tenant = await db.get(Tenant, user.tenant_id)
    if tenant is None or not tenant.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive"
        )

    if user.two_factor_enabled:
        if not data.mfa_code:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Two-factor code required",
                headers={"WWW-Authenticate": "Bearer"},
            )
        try:
            verify_login_code(user, data.mfa_code)
        except HTTPException:
            # A wrong code counts toward the same lock as a wrong password.
            user.login_attempts = (user.login_attempts or 0) + 1
            if user.login_attempts >= MAX_FAILED_LOGINS:
                user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
                user.login_attempts = 0
            await db.commit()
            raise _invalid_login()

    # Create tokens
    access_token = create_access_token(data=session_claims(user))
    refresh_token = create_refresh_token(data=session_claims(user))

    # A good password clears earlier failures and any lock.
    user.login_attempts = 0
    user.locked_until = None
    # Update last login
    user.last_login = utc_now()
    await db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=_access_expires_in(),
    )


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    """Get current user information"""
    return current_user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """End every session of this user: access and refresh tokens issued so far stop working."""
    current_user.token_version = (current_user.token_version or 0) + 1
    await record_audit(
        db,
        request=request,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        action="auth.logout",
        resource_type="user",
        resource_id=str(current_user.id),
        changes={},
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(data: RefreshTokenRequest, db: AsyncSession = Depends(get_db)):
    """Exchange a valid refresh token for a new access token."""
    payload = decode_token(data.refresh_token, REFRESH_TOKEN_TYPE)
    user = await load_active_user(db, payload["sub"])
    if user is None:
        raise credentials_exception()
    require_current_session(payload, user)
    access_token = create_access_token(data=session_claims(user))
    return TokenResponse(
        access_token=access_token,
        expires_in=_access_expires_in(),
    )


GOOGLE_NOT_SET_UP = "Google sign-in is not set up yet. A platform administrator can add it in Settings."


@router.get("/google/status")
async def google_status(db: AsyncSession = Depends(get_db)):
    """Whether the login page should offer Google. Reveals nothing about the credentials."""
    try:
        config = await google_oauth.load_config(db)
    except google_oauth.GoogleOAuthNotConfiguredError:
        return {"enabled": False}
    return {"enabled": config is not None and bool(settings.PUBLIC_BASE_URL)}


@router.get("/google/start")
async def google_start(
    target: Literal["web", "mobile"] = Query("web"),
    db: AsyncSession = Depends(get_db),
):
    """Send the browser to Google's consent screen with a signed state value.

    [target] says where the sign-in returns: the web app (default) or the mobile app.
    """
    try:
        config = await google_oauth.load_config(db)
        if config is None:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=GOOGLE_NOT_SET_UP)
        url = google_oauth.authorization_url(config, google_oauth.create_state(target))
    except google_oauth.GoogleOAuthNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    return RedirectResponse(url, status_code=status.HTTP_302_FOUND)


@router.get("/google/callback")
async def google_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    """Finish a Google sign-in. Every outcome redirects the browser to the app; failures carry a safe message.

    Web sign-ins return to the web app. Mobile sign-ins return to the app's URL scheme. Only the
    fixed targets in google_oauth are ever used, so no address comes from the request.
    """
    target = google_oauth.TARGET_WEB
    if state:
        # A cancelled or failed sign-in still returns to where it started. A state that does not verify
        # falls back to the web app, so a forged value can never choose the mobile return address.
        try:
            target = google_oauth.verify_state(state)
        except google_oauth.GoogleOAuthError:
            target = google_oauth.TARGET_WEB

    def failed(message: str) -> RedirectResponse:
        if target == google_oauth.TARGET_MOBILE:
            return RedirectResponse(
                f"{google_oauth.MOBILE_RETURN_URL}?{urlencode({'google_error': message})}",
                status_code=status.HTTP_302_FOUND,
            )
        return RedirectResponse(
            f"{settings.FRONTEND_URL}/auth/login?{urlencode({'google_error': message})}",
            status_code=status.HTTP_302_FOUND,
        )

    if error or not code or not state:
        return failed("Google sign-in was cancelled.")
    try:
        config = await google_oauth.load_config(db)
        if config is None:
            return failed(GOOGLE_NOT_SET_UP)
        google_oauth.verify_state(state)
        profile = await google_oauth.fetch_profile(config, code)
        user, created = await google_oauth.resolve_user(db, profile)
    except (google_oauth.GoogleOAuthError, google_oauth.GoogleOAuthNotConfiguredError) as exc:
        await db.rollback()
        return failed(str(exc))

    user.login_attempts = 0
    user.locked_until = None
    user.last_login = utc_now()
    await record_audit(
        db,
        request=request,
        tenant_id=user.tenant_id,
        user_id=user.id,
        action="auth.google.signup" if created else "auth.google.login",
        resource_type="user",
        resource_id=str(user.id),
        changes={"provider": "google"},
    )
    await db.commit()
    await db.refresh(user)
    fragment = google_oauth.redirect_fragment(
        create_access_token(data=session_claims(user)),
        create_refresh_token(data=session_claims(user)),
        _access_expires_in(),
    )
    return RedirectResponse(
        f"{google_oauth.return_base(target, settings.FRONTEND_URL)}#{fragment}",
        status_code=status.HTTP_302_FOUND,
    )
