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
    Return (users, total) — all users, paginated, most recent first.
    """
    raise NotImplementedError


async def create_user(
    db: AsyncSession,
    *,
    data: UserInviteRequest,
) -> User:
    """
    Create a new user (admin invite flow).

    Invite flow uses a stateless JWT (purpose="invite", exp 7d), NOT a temp
    password.  Create the user with an unusable password hash; the real
    password is set later via POST /v1/auth/invite/accept.

    Raises 409 (EMAIL_TAKEN) if the email is already registered.
    """
    raise NotImplementedError


async def get_user_or_404(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
) -> User:
    """
    Load a User by id.  Raise 404 if not found.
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
    """
    raise NotImplementedError


async def deactivate(
    db: AsyncSession,
    *,
    user: User,
) -> User:
    """
    Deactivate a user account (is_active = False).
    Caller must also revoke that user's refresh tokens.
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
    """
    raise NotImplementedError
