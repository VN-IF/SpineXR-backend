"""
app/services/admin_service.py

Business logic for admin user management and audit log viewing.
Routes in api/v1/admin.py must not contain business logic — call these
functions instead.

Ticket: BE-ADMIN
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import conflict, not_found
from app.models.audit_log import AuditLog
from app.models.user import User

if TYPE_CHECKING:
    from app.schemas.user import UserInviteRequest, UserUpdateRoleRequest


async def list_users(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[User], int]:
    """
    Return (users, total) — all users, paginated.

    TODO (BE-ADMIN):
        q = select(User).order_by(User.created_at.desc())
        total = await db.scalar(select(func.count()).select_from(q.subquery()))
        rows = await db.scalars(q.offset((page - 1) * page_size).limit(page_size))
        return list(rows), total
    """
    raise NotImplementedError


async def create_user(
    db: AsyncSession,
    *,
    data: UserInviteRequest,
) -> User:
    """
    Create a new user (admin invite flow).

    Raises 409 if the email is already registered.

    Note: password hashing is done here using core/security.hash_password().
    A temporary password or invite token strategy is TBD.

    TODO (BE-ADMIN):
        from app.core.security import hash_password
        existing = await db.scalar(select(User).where(User.email == data.email))
        if existing:
            raise conflict("A user with this email already exists.",
                           error_code="EMAIL_TAKEN")
        user = User(
            email=data.email,
            full_name=data.full_name,
            hashed_password=hash_password("changeme"),  # or send invite email
            role="doctor",
        )
        db.add(user)
        await db.flush()
        return user
    """
    raise NotImplementedError


async def get_user_or_404(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
) -> User:
    """
    Load a User by id.  Raise 404 if not found.

    TODO (BE-ADMIN):
        user = await db.get(User, user_id)
        if not user:
            raise not_found("User")
        return user
    """
    raise NotImplementedError


async def update_role(
    db: AsyncSession,
    *,
    user: User,
    data: UserUpdateRoleRequest,
) -> User:
    """
    Change the role of an existing user (doctor ↔ admin).

    TODO (BE-ADMIN):
        user.role = data.role
        await db.flush()
        return user
    """
    raise NotImplementedError


async def deactivate(
    db: AsyncSession,
    *,
    user: User,
) -> User:
    """
    Deactivate a user account (is_active = False).

    TODO (BE-ADMIN):
        user.is_active = False
        await db.flush()
        return user
    """
    raise NotImplementedError


async def list_audit_logs(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[AuditLog], int]:
    """
    Return (audit_logs, total), most recent first, paginated.

    TODO (BE-ADMIN):
        q = select(AuditLog).order_by(AuditLog.created_at.desc())
        total = await db.scalar(select(func.count()).select_from(q.subquery()))
        rows = await db.scalars(q.offset((page - 1) * page_size).limit(page_size))
        return list(rows), total
    """
    raise NotImplementedError
