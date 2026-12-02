"""Account recovery, email verification, invitations and two-factor authentication.

Every endpoint that accepts a secret or a code is rate limited. Responses to password reset
requests never reveal whether an account exists.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.models import Tenant, User
from app.schemas.schemas import PASSWORD_MAX_BYTES, TokenResponse
from app.security.audit import record_audit
from app.security.rate_limit import limit
from app.security.secret_box import get_secret_box
from app.security.security import (
    create_access_token,
    create_refresh_token,
    get_current_user,
    hash_password,
    session_claims,
)
from app.services import account_email
from app.services import one_time_tokens as tokens
from app.services import totp
from app.services.clock import utc_now

router = APIRouter(prefix="/auth", tags=["Account"])

RESET_REQUESTED = {"detail": "If an account exists for that email, a reset link has been sent."}


def _strong_password(value: str) -> str:
    if len(value.encode("utf-8")) > PASSWORD_MAX_BYTES:
        raise ValueError(f"Password must be at most {PASSWORD_MAX_BYTES} bytes")
    if not any(c.isupper() for c in value):
        raise ValueError("Password must contain uppercase letter")
    if not any(c.isdigit() for c in value):
        raise ValueError("Password must contain number")
    return value


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=8)

    @field_validator("new_password")
    @classmethod
    def check_password(cls, value: str) -> str:
        return _strong_password(value)


class TokenOnly(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class CodeRequest(BaseModel):
    code: str = Field(min_length=6, max_length=6)


class MfaSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str


class InvitationAccept(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8)

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str) -> str:
        return _strong_password(value)


@router.post(
    "/password/forgot",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(limit("password_forgot", per=5, window_seconds=900))],
)
async def forgot_password(data: ForgotPasswordRequest, db: AsyncSession = Depends(get_db)):
    user = (await db.execute(select(User).where(User.email == data.email))).scalar_one_or_none()
    if user is not None and user.is_active:
        raw, _ = await tokens.issue_token(
            db,
            purpose=tokens.PURPOSE_PASSWORD_RESET,
            tenant_id=user.tenant_id,
            user_id=user.id,
        )
        await db.commit()
        await account_email.send_password_reset(user.email, raw)
    return RESET_REQUESTED


@router.post(
    "/password/reset",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(limit("password_reset", per=10, window_seconds=900))],
)
async def reset_password(data: ResetPasswordRequest, request: Request, db: AsyncSession = Depends(get_db)):
    try:
        token = await tokens.consume_token(db, purpose=tokens.PURPOSE_PASSWORD_RESET, raw=data.token)
    except tokens.InvalidTokenError:
        raise HTTPException(status_code=400, detail="Token is invalid or has expired")
    user = await db.get(User, token.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=400, detail="Token is invalid or has expired")
    user.password_hash = hash_password(data.new_password)
    user.token_version = (user.token_version or 0) + 1
    user.login_attempts = 0
    user.locked_until = None
    await record_audit(
        db,
        request=request,
        tenant_id=user.tenant_id,
        user_id=user.id,
        action="auth.password.reset",
        resource_type="user",
        resource_id=str(user.id),
        changes={"sessions_ended": True},
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/verify-email/request",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(limit("verify_request", per=5, window_seconds=900))],
)
async def request_email_verification(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.email_verified:
        return {"detail": "Email is already verified"}
    raw, _ = await tokens.issue_token(
        db,
        purpose=tokens.PURPOSE_EMAIL_VERIFY,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
    )
    await db.commit()
    await account_email.send_email_verification(current_user.email, raw)
    return {"detail": "A verification link has been sent"}


@router.post(
    "/verify-email",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(limit("verify_confirm", per=10, window_seconds=900))],
)
async def confirm_email(data: TokenOnly, request: Request, db: AsyncSession = Depends(get_db)):
    try:
        token = await tokens.consume_token(db, purpose=tokens.PURPOSE_EMAIL_VERIFY, raw=data.token)
    except tokens.InvalidTokenError:
        raise HTTPException(status_code=400, detail="Token is invalid or has expired")
    user = await db.get(User, token.user_id)
    if user is None:
        raise HTTPException(status_code=400, detail="Token is invalid or has expired")
    user.email_verified = True
    await record_audit(
        db,
        request=request,
        tenant_id=user.tenant_id,
        user_id=user.id,
        action="auth.email.verified",
        resource_type="user",
        resource_id=str(user.id),
        changes={},
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/invitations/accept",
    response_model=TokenResponse,
    dependencies=[Depends(limit("invitation_accept", per=10, window_seconds=900))],
)
async def accept_invitation(data: InvitationAccept, request: Request, db: AsyncSession = Depends(get_db)):
    try:
        token = await tokens.consume_token(db, purpose=tokens.PURPOSE_INVITATION, raw=data.token)
    except tokens.InvalidTokenError:
        raise HTTPException(status_code=400, detail="Token is invalid or has expired")
    email = (token.payload or {}).get("email", "")
    if await db.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(status_code=409, detail="This email already has an account")
    tenant = await db.get(Tenant, token.tenant_id)
    if tenant is None or not tenant.is_active:
        raise HTTPException(status_code=400, detail="Token is invalid or has expired")
    user = User(
        tenant_id=tenant.id,
        email=email,
        password_hash=hash_password(data.password),
        first_name=data.first_name,
        last_name=data.last_name,
        role=token.payload["role"],
        email_verified=True,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    await record_audit(
        db,
        request=request,
        tenant_id=tenant.id,
        user_id=user.id,
        action="user.invitation.accepted",
        resource_type="user",
        resource_id=str(user.id),
        changes={"role": user.role},
    )
    await db.commit()
    return TokenResponse(
        access_token=create_access_token(data=session_claims(user)),
        refresh_token=create_refresh_token(data=session_claims(user)),
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


# --- two-factor authentication -------------------------------------------------


def _pending_or_active_secret(user: User) -> dict:
    if not user.two_factor_secret:
        raise HTTPException(status_code=400, detail="Set up two-factor authentication first")
    return get_secret_box().open(user.two_factor_secret)


def _check_code(user: User, code: str) -> int:
    """Verify a code against the stored secret. Each step can be used once."""
    values = _pending_or_active_secret(user)
    step = totp.matching_step(values["secret"], code, utc_now().timestamp())
    last_used = int(values.get("last_step", "-1"))
    if step is None or step <= last_used:
        raise HTTPException(status_code=400, detail="The code is not valid")
    user.two_factor_secret = get_secret_box().seal({**values, "last_step": str(step)})
    return step


@router.post("/mfa/setup", response_model=MfaSetupResponse)
async def mfa_setup(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.two_factor_enabled:
        raise HTTPException(status_code=409, detail="Two-factor authentication is already on")
    secret = totp.new_secret()
    current_user.two_factor_secret = get_secret_box().seal({"secret": secret, "last_step": "-1"})
    await db.commit()
    return MfaSetupResponse(secret=secret, otpauth_uri=totp.provisioning_uri(secret, current_user.email))


@router.post(
    "/mfa/enable",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(limit("mfa_code", per=10, window_seconds=300))],
)
async def mfa_enable(
    data: CodeRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.two_factor_enabled:
        raise HTTPException(status_code=409, detail="Two-factor authentication is already on")
    _check_code(current_user, data.code)
    current_user.two_factor_enabled = True
    await record_audit(
        db,
        request=request,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        action="auth.mfa.enabled",
        resource_type="user",
        resource_id=str(current_user.id),
        changes={},
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/mfa/disable",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(limit("mfa_code", per=10, window_seconds=300))],
)
async def mfa_disable(
    data: CodeRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not current_user.two_factor_enabled:
        raise HTTPException(status_code=409, detail="Two-factor authentication is not on")
    _check_code(current_user, data.code)
    current_user.two_factor_enabled = False
    current_user.two_factor_secret = None
    await record_audit(
        db,
        request=request,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        action="auth.mfa.disabled",
        resource_type="user",
        resource_id=str(current_user.id),
        changes={},
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def verify_login_code(user: User, code: str) -> None:
    """Used by login when the account has two-factor on. A wrong code raises 401."""
    try:
        _check_code(user, code)
    except HTTPException:
        raise HTTPException(status_code=401, detail="Invalid email or password")

