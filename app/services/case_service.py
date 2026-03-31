"""
app/services/case_service.py

Business logic for case management.
Routes in api/v1/cases.py must not contain business logic — call these
functions instead.

Ticket: BE-CASES
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import log as audit_log
from app.core.audit import ACTION_CASE_CREATE, ACTION_NOTE_UPDATE
from app.core.exceptions import forbidden, not_found
from app.models.case import Case

if TYPE_CHECKING:
    from app.models.user import User
    from app.schemas.case import CaseCreate, CaseUpdate


async def list_cases(
    db: AsyncSession,
    *,
    user: User,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Case], int]:
    """
    Return (cases, total) for the current user.

    Doctors see only their own active cases.
    Admins see all active cases.

    TODO (BE-CASES):
        q = select(Case).where(Case.deleted_at.is_(None))
        if user.role != "admin":
            q = q.where(Case.created_by == user.id)
        total = await db.scalar(select(func.count()).select_from(q.subquery()))
        rows = await db.scalars(q.order_by(Case.created_at.desc())
                                 .offset((page - 1) * page_size)
                                 .limit(page_size))
        return list(rows), total
    """
    raise NotImplementedError


async def create(
    db: AsyncSession,
    *,
    owner: User,
    data: CaseCreate,
) -> Case:
    """
    Create a new Case row and write an audit entry.

    TODO (BE-CASES):
        case = Case(created_by=owner.id, **data.model_dump())
        db.add(case)
        await db.flush()          # get case.id without committing
        await audit_log(db, ACTION_CASE_CREATE, user_id=owner.id, resource_id=case.id)
        return case
    """
    raise NotImplementedError


async def get_or_404(
    db: AsyncSession,
    *,
    case_id: uuid.UUID,
    user: User,
) -> Case:
    """
    Load a Case by id.  Raise 404 if not found or soft-deleted.
    Raise 403 if the requesting doctor does not own the case.

    TODO (BE-CASES):
        case = await db.get(Case, case_id)
        if not case or case.deleted_at is not None:
            raise not_found("Case")
        if user.role != "admin" and case.created_by != user.id:
            raise forbidden("You do not have access to this case.")
        return case
    """
    raise NotImplementedError


async def update(
    db: AsyncSession,
    *,
    case: Case,
    data: CaseUpdate,
    user: User,
) -> Case:
    """
    Patch patient_code and/or notes on an existing case.

    TODO (BE-CASES):
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(case, field, value)
        case.updated_at = datetime.now(timezone.utc)
        await db.flush()
        await audit_log(db, ACTION_NOTE_UPDATE, user_id=user.id, resource_id=case.id)
        return case
    """
    raise NotImplementedError


async def soft_delete(
    db: AsyncSession,
    *,
    case: Case,
    user: User,
) -> None:
    """
    Soft-delete a case by setting deleted_at.  Does NOT delete uploads from S3.

    TODO (BE-CASES):
        case.deleted_at = datetime.now(timezone.utc)
        await db.flush()
    """
    raise NotImplementedError
