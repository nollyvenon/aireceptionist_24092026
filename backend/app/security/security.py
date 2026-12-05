"""Authentication primitives: password hashing, JWT issue and verify, and the
current-user dependency.

Every token carries a "type" claim. Only access tokens authenticate API
requests; refresh tokens are accepted only by POST /auth/refresh.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer
import bcrypt
import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from app.config import settings
from app.database import get_db
from app.models.models import Tenant, User
from app.services.system_logs import add_system_log

ACCESS_TOKEN_TYPE = "access"
REFRESH_TOKEN_TYPE = "refresh"

# Password hashing uses the bcrypt library directly. Its output is the standard $2b$
# format, so hashes stored by earlier versions (passlib with bcrypt) still verify.
BCRYPT_ROUNDS = 12

# HTTP Bearer scheme
security = HTTPBearer()


def hash_password(password: str) -> str:
    """Hash a password with bcrypt. Returns a $2b$ hash string."""
    salt = bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("ascii")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Check a password against a stored bcrypt hash. A malformed stored hash never verifies."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except ValueError:
        return False


def credentials_exception() -> HTTPException:
    """The one 401 used for every authentication failure, so responses do not say why."""
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _encode_token(data: dict, token_type: str, lifetime: timedelta) -> str:
    issued_at = datetime.now(timezone.utc)
    claims = {**data, "type": token_type, "iat": issued_at, "exp": issued_at + lifetime}
    return jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_access_token(
    data: dict,
    expires_delta: Optional[timedelta] = None
) -> str:
    """Create JWT access token"""
    lifetime = expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return _encode_token(data, ACCESS_TOKEN_TYPE, lifetime)


def create_refresh_token(data: dict) -> str:
    """Create JWT refresh token"""
    return _encode_token(
        data, REFRESH_TOKEN_TYPE, timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    )


def decode_token(token: str, expected_type: str) -> dict:
    """Verify signature, expiry and token type. Any mismatch raises 401."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except jwt.InvalidTokenError as exc:
        raise credentials_exception() from exc
    if payload.get("type") != expected_type or not isinstance(payload.get("sub"), str):
        raise credentials_exception()
    return payload


async def load_active_user(db: AsyncSession, user_id: str) -> Optional[User]:
    """Return the user only when the user and their tenant are both active."""
    try:
        user_uuid = UUID(user_id)
    except ValueError:
        return None
    result = await db.execute(
        select(User)
        .join(Tenant, Tenant.id == User.tenant_id)
        .where(
            User.id == user_uuid,
            User.is_active.is_(True),
            Tenant.is_active.is_(True),
        )
    )
    return result.scalar_one_or_none()


async def record_suspended_refusal(db: AsyncSession, user_id: str, source: str) -> None:
    """Log a refusal whose only cause is a suspended tenant. Refusals for other reasons are not logged here."""
    try:
        user_uuid = UUID(user_id)
    except ValueError:
        return
    tenant_id = (
        await db.execute(
            select(Tenant.id)
            .join(User, User.tenant_id == Tenant.id)
            .where(User.id == user_uuid, Tenant.is_active.is_(False))
        )
    ).scalar_one_or_none()
    if tenant_id is None:
        return
    add_system_log(
        db,
        level="warning",
        component="tenant.access",
        message="Request refused: tenant is suspended",
        tenant_id=tenant_id,
        details={"source": source, "user_id": user_id},
    )
    await db.commit()


def session_claims(user: User) -> dict:
    """Claims that bind a token to the user's current session version."""
    return {"sub": str(user.id), "ver": user.token_version or 0}


def require_current_session(payload: dict, user: User) -> None:
    """A token stops working once the user logs out: its version must match the user's current one.

    Tokens issued before versioning carry no "ver" claim and count as version 0.
    """
    if int(payload.get("ver", 0)) != (user.token_version or 0):
        raise credentials_exception()


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    """Get current authenticated user from a bearer access token"""
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise credentials_exception()

    payload = decode_token(auth_header.split(" ", 1)[1], ACCESS_TOKEN_TYPE)
    user = await load_active_user(db, payload["sub"])
    if user is None:
        await record_suspended_refusal(db, payload["sub"], source="api")
        raise credentials_exception()
    require_current_session(payload, user)
    return user


async def get_current_tenant_id(
    current_user: User = Depends(get_current_user),
) -> UUID:
    """Get current user's tenant ID"""
    return current_user.tenant_id


# Permission decorators
def require_role(*roles):
    """Require specific roles"""
    async def role_checker(current_user: User = Depends(get_current_user)):
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not enough permissions"
            )
        return current_user
    return role_checker


def require_permission(permission: str):
    """Require specific permission"""
    async def permission_checker(current_user: User = Depends(get_current_user)):
        user_permissions = current_user.permissions or {}
        if not user_permissions.get(permission, False):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not enough permissions"
            )
        return current_user
    return permission_checker
