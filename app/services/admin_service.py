"""
app/services/admin_service.py

Business logic for admin user management and audit log viewing.
Routes in api/v1/admin.py must not contain business logic — call these
functions instead.

Ticket: BE-ADMIN
"""

from __future__ import annotations

import logging
import secrets
import uuid
from typing import TYPE_CHECKING

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.audit import (
    ACTION_USER_ACTIVATE,
    ACTION_USER_DEACTIVATE,
    ACTION_USER_INVITE,
    ACTION_USER_ROLE_UPDATE,
)
from app.core.audit import (
    log as audit_log,
)
from app.core.email import send_invite_email
from app.core.exceptions import bad_request, conflict, not_found
from app.core.security import create_invite_token, hash_password
from app.models.audit_log import AuditLog
from app.models.refresh_token import RefreshToken
from app.models.user import User

if TYPE_CHECKING:
    from app.schemas.user import UserInviteRequest, UserUpdateRoleRequest


logger = logging.getLogger(__name__)


# ── User listing ─────────────────────────────────────────────────────────────


async def list_users(
    db: AsyncSession,
    *,
    role: str | None = None,
    is_active: bool | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[User], int]:
    """
    Return (users, total) — all users, paginated, most recent first.
    Optional filters: role, is_active.
    """
    q = select(User)
    if role is not None:
        q = q.where(User.role == role)
    if is_active is not None:
        q = q.where(User.is_active == is_active)

    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    rows = await db.scalars(
        q.order_by(User.created_at.desc())
         .offset((page - 1) * page_size)
         .limit(page_size)
    )
    return list(rows), total or 0


# ── Invite / create ──────────────────────────────────────────────────────────


async def create_user(
    db: AsyncSession,
    *,
    data: UserInviteRequest,
    current_user: User,
) -> User:
    """
    Create a new user via the admin invite flow.

    Uses a stateless JWT (purpose="invite", exp 7d) — NOT a temp password.
    The user is created with an unusable password hash; the real password is
    set later via POST /v1/auth/invite/accept.

    Raises 409 (EMAIL_TAKEN) if the email is already registered.
    """
    email = data.email.lower()
    existing = await db.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise conflict("A user with this email already exists.", error_code="EMAIL_TAKEN")

    # Unusable password hash — bcrypt of a high-entropy random string.
    unusable_hash = hash_password(secrets.token_urlsafe(32))

    user = User(
        email=email,
        hashed_password=unusable_hash,
        full_name=data.full_name,
        role="doctor",
        is_active=True,
    )
    db.add(user)
    await db.flush()

    # Generate stateless invite token and send email.
    token = create_invite_token(str(user.id))
    accept_link = f"{settings.FRONTEND_URL}/accept-invite?token={token}"
    try:
        await send_invite_email(user.email, data.full_name, accept_link)
    except Exception:
        logger.exception("Failed to send invite email to %s", user.email)

    await audit_log(
        db,
        ACTION_USER_INVITE,
        user_id=current_user.id,
        resource_id=user.id,
    )
    return user


# ── Lookup ───────────────────────────────────────────────────────────────────


async def get_user_or_404(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
) -> User:
    """Load a User by id. Raise 404 if not found."""
    user = await db.get(User, user_id)
    if user is None:
        raise not_found("User")
    return user


# ── Last-active-admin guard ──────────────────────────────────────────────────


async def _is_last_active_admin(db: AsyncSession, target: User) -> bool:
    """
    True iff `target` is currently an active admin AND removing/demoting them
    would leave zero active admins in the system.
    """
    if target.role != "admin" or not target.is_active:
        return False
    count = await db.scalar(
        select(func.count())
        .select_from(User)
        .where(User.role == "admin", User.is_active.is_(True))
    )
    return (count or 0) <= 1


# ── Role update ──────────────────────────────────────────────────────────────


async def update_role(
    db: AsyncSession,
    *,
    user: User,
    data: UserUpdateRoleRequest,
    current_user: User,
) -> User:
    """
    Change the role of an existing user (doctor ↔ admin).

    Raises:
      400 CANNOT_MODIFY_SELF_ROLE — admin tries to change own role.
      400 LAST_ADMIN — would demote the last active admin.
    """
    if user.id == current_user.id:
        raise bad_request(
            "Admins cannot change their own role.",
            error_code="CANNOT_MODIFY_SELF_ROLE",
        )

    new_role = data.role
    old_role = user.role

    # If demoting from admin → doctor, ensure another active admin exists.
    if old_role == "admin" and new_role != "admin":
        if await _is_last_active_admin(db, user):
            raise bad_request(
                "Cannot remove the last active admin.",
                error_code="LAST_ADMIN",
            )

    if old_role == new_role:
        await audit_log(
            db,
            ACTION_USER_ROLE_UPDATE,
            user_id=current_user.id,
            resource_id=user.id,
            metadata={"from": old_role, "to": new_role},
        )
        return user

    user.role = new_role
    await db.flush()

    await audit_log(
        db,
        ACTION_USER_ROLE_UPDATE,
        user_id=current_user.id,
        resource_id=user.id,
        metadata={"from": old_role, "to": new_role},
    )
    return user


# ── Deactivate / activate ────────────────────────────────────────────────────


async def deactivate(
    db: AsyncSession,
    *,
    user: User,
    current_user: User,
) -> User:
    """
    Deactivate a user account (is_active = False) and revoke all of that
    user's refresh tokens.

    Raises:
      400 CANNOT_DEACTIVATE_SELF — admin tries to deactivate own account.
      400 LAST_ADMIN — would deactivate the last active admin.
    """
    if user.id == current_user.id:
        raise bad_request(
            "Admins cannot deactivate their own account.",
            error_code="CANNOT_DEACTIVATE_SELF",
        )

    if await _is_last_active_admin(db, user):
        raise bad_request(
            "Cannot deactivate the last active admin.",
            error_code="LAST_ADMIN",
        )

    if user.is_active:
        user.is_active = False
        # Revoke all of the target user's refresh tokens.
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id, RefreshToken.revoked.is_(False))
            .values(revoked=True)
        )
        await db.flush()

    await audit_log(
        db,
        ACTION_USER_DEACTIVATE,
        user_id=current_user.id,
        resource_id=user.id,
    )
    return user


async def activate(
    db: AsyncSession,
    *,
    user: User,
    current_user: User,
) -> User:
    """Activate a previously deactivated user account (is_active = True)."""
    if not user.is_active:
        user.is_active = True
        await db.flush()

    await audit_log(
        db,
        ACTION_USER_ACTIVATE,
        user_id=current_user.id,
        resource_id=user.id,
    )
    return user


# ── Audit log viewer ─────────────────────────────────────────────────────────


async def list_audit_logs(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[AuditLog], int]:
    """Return (audit_logs, total), most recent first, paginated."""
    total = await db.scalar(select(func.count()).select_from(AuditLog))
    rows = await db.scalars(
        select(AuditLog)
        .order_by(AuditLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(rows), total or 0
