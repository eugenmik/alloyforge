"""Authentication core: password hashing, JWT issuing/verification, FastAPI deps."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import AsyncSessionLocal


logger = logging.getLogger("alloyforge.auth")


# ─── Configuration (read from env) ──────────────────────────────────────

# JWT secret — REQUIRED in production. Backend will refuse to start if not set.
# In development can be set via .env. Generate with: python -c 'import secrets; print(secrets.token_urlsafe(32))'
def _get_jwt_secret() -> str:
    secret = os.environ.get("JWT_SECRET", "").strip()
    if not secret or len(secret) < 16:
        # Defensive: emit warning but allow fallback in development
        if os.environ.get("DEBUG", "").lower() == "true":
            logger.warning(
                "JWT_SECRET not set or too short — using insecure default. "
                "DO NOT USE IN PRODUCTION."
            )
            return "INSECURE-DEFAULT-FOR-DEV-ONLY-DO-NOT-USE-IN-PROD-x" * 2
        raise RuntimeError(
            "JWT_SECRET environment variable must be set to at least 16 chars "
            "for production. Generate with: "
            "python -c 'import secrets; print(secrets.token_urlsafe(32))'"
        )
    return secret


JWT_ALGORITHM = "HS256"
JWT_EXPIRY_HOURS = int(os.environ.get("JWT_EXPIRY_HOURS", "24"))


# ─── Password hashing ───────────────────────────────────────────────────

def hash_password(password: str) -> str:
    """Hash a password with bcrypt. Returns the hash string."""
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters")
    if len(password) > 72:
        # bcrypt only uses first 72 bytes; truncate to be explicit
        password = password[:72]
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Constant-time password verification."""
    if not password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(
            password.encode("utf-8")[:72], password_hash.encode("utf-8")
        )
    except Exception:
        return False


# ─── JWT tokens ─────────────────────────────────────────────────────────

def create_access_token(user_id: int, email: str, role: str) -> str:
    """Issue a JWT for the given user."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=JWT_EXPIRY_HOURS)).timestamp()),
    }
    return jwt.encode(payload, _get_jwt_secret(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> Optional[dict]:
    """Decode and verify a JWT. Returns payload or None if invalid."""
    try:
        return jwt.decode(token, _get_jwt_secret(), algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        logger.info("JWT expired")
        return None
    except jwt.InvalidTokenError as e:
        logger.info(f"JWT invalid: {e}")
        return None


# ─── FastAPI dependencies ───────────────────────────────────────────────

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> User:
    """FastAPI dependency that requires a valid JWT.

    Returns the User record. Raises 401 if no token, invalid, or user not found.

    Token is accepted from:
      - Authorization: Bearer <token> header
      - 'auth_token' cookie (for browser-based access)
    """
    token: Optional[str] = None
    if credentials and credentials.scheme.lower() == "bearer":
        token = credentials.credentials
    if not token:
        token = request.cookies.get("auth_token")

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_id = int(payload["sub"])
    except (KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed token",
        )

    async with AsyncSessionLocal() as session:
        result = await session.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if not user or not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User not found or inactive",
            )
        return user


async def require_admin(user: User = Depends(get_current_user)) -> User:
    """Dependency that additionally requires admin role."""
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )
    return user
