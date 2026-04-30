"""
app/services/auth_service.py

Business logic for authentication (login, register, token refresh, logout).
Routes in api/v1/auth.py must not contain business logic — call these
functions instead.

Ticket: BE-AUTH
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.exceptions import bad_request, conflict, unauthorized
from app.core.security import (
    create_access_token,
    create_password_reset_token,
    create_refresh_token,
    hash_password,
    verify_invite_token,
    verify_password,
    verify_password_reset_token,
)
from app.core.email import send_password_reset_email
from app.models.refresh_token import RefreshToken
from app.models.user import User

if TYPE_CHECKING:
    from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse

logger = logging.getLogger(__name__)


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


async def request_password_reset(
    db: AsyncSession,
    *,
    email: str,
) -> None:
    """
    Send a password reset email. Always returns silently to prevent user enumeration.
    """
    user = await db.scalar(select(User).where(User.email == email))
    if not user or not user.is_active:
        return

    token = create_password_reset_token(str(user.id))
    reset_link = f"{settings.FRONTEND_URL}/reset-password?token={token}"

    try:
        await send_password_reset_email(user.email, reset_link)
    except Exception:
        logger.exception("Failed to send password reset email to %s", email)


async def confirm_password_reset(
    db: AsyncSession,
    *,
    token: str,
    new_password: str,
) -> None:
    """
    Validate reset token, update password, revoke all active refresh tokens.

    Raises 400 if the token is invalid or expired.
    """
    try:
        user_id = verify_password_reset_token(token)
    except ValueError as exc:
        code = str(exc)
        msg = "Reset token has expired." if code == "RESET_TOKEN_EXPIRED" else "Invalid or expired reset token."
        raise bad_request(msg, error_code=code)

    user = await db.get(User, uuid.UUID(user_id))
    if not user or not user.is_active:
        raise bad_request("Invalid or expired reset token.", error_code="INVALID_RESET_TOKEN")

    user.hashed_password = hash_password(new_password)

    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked == False)  # noqa: E712
        .values(revoked=True)
    )
    await db.flush()


async def accept_invite(
    db: AsyncSession,
    *,
    token: str,
    password: str,
) -> None:
    """
    Validate an invite JWT and set the new user's password for the first time.

    Raises 400 if the token is invalid or expired.
    """
    try:
        user_id = verify_invite_token(token)
    except ValueError as exc:
        code = str(exc)
        msg = (
            "Invite token has expired."
            if code == "INVITE_TOKEN_EXPIRED"
            else "Invalid or expired invite token."
        )
        raise bad_request(msg, error_code=code)

    user = await db.get(User, uuid.UUID(user_id))
    if not user or not user.is_active:
        raise bad_request(
            "Invalid or expired invite token.",
            error_code="INVALID_INVITE_TOKEN",
        )

    user.hashed_password = hash_password(password)
    await db.flush()
