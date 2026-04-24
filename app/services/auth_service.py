"""
app/services/auth_service.py

Business logic for authentication (login, register, token refresh, logout).
Routes in api/v1/auth.py must not contain business logic — call these
functions instead.

Ticket: BE-AUTH
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import bad_request, conflict, unauthorized
from app.core.security import (
    create_access_token,
    create_refresh_token,
    hash_password,
    verify_password,
)
from app.models.refresh_token import RefreshToken
from app.models.user import User

if TYPE_CHECKING:
    from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse


async def register(
    db: AsyncSession,
    *,
    data: RegisterRequest,
) -> User:
    """
    Create a new user account.  Raises 409 if email already exists.

    TODO (BE-AUTH):
        from app.core.security import hash_password
        existing = await db.scalar(select(User).where(User.email == data.email))
        if existing:
            raise conflict("Email already registered.", error_code="EMAIL_TAKEN")
        user = User(
            email=data.email,
            full_name=data.full_name,
            hashed_password=hash_password(data.password),
        )
        db.add(user)
        await db.flush()
        return user
    """
    raise NotImplementedError


async def login(
    db: AsyncSession,
    *,
    email: str,
    password: str,
) -> tuple[str, str]:
    """
    Verify credentials and return (access_token, raw_refresh_token).

    Raises 401 on invalid credentials (do not distinguish wrong email vs wrong
    password to prevent user enumeration).
    """
    user = await db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(password, user.hashed_password) or not user.is_active:
        raise unauthorized("Invalid email or password.", error_code="INVALID_CREDENTIALS")
    access_token = create_access_token(str(user.id), user.role)
    raw_token, token_hash, expires_at = create_refresh_token()

    db.add(RefreshToken(user_id=user.id, token_hash=token_hash, expires_at=expires_at))
    await db.flush()

    return access_token, raw_token


async def refresh(
    db: AsyncSession,
    *,
    raw_token: str,
) -> tuple[str, str]:
    """
    Rotate a refresh token: revoke the old one, issue a new pair.

    Raises 401 if the token is not found, expired, or already revoked.
    """
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    stored = await db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    )
    if not stored or stored.revoked or stored.expires_at < datetime.now(timezone.utc):
        raise unauthorized("Invalid or expired refresh token.", error_code="INVALID_REFRESH_TOKEN")

    stored.revoked = True

    user = await db.get(User, stored.user_id)
    if not user or not user.is_active:
        raise unauthorized("Invalid or expired refresh token.", error_code="INVALID_REFRESH_TOKEN")    

    access_token = create_access_token(str(user.id), user.role)
    raw_new, new_hash, expires_at = create_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=new_hash, expires_at=expires_at))
    await db.flush()

    return access_token, raw_new


async def logout(
    db: AsyncSession,
    *,
    raw_token: str,
) -> None:
    """Revoke a refresh token. Silent no-op if token is not found."""
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    stored = await db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    )
    if stored:
        stored.revoked = True
        await db.flush()
