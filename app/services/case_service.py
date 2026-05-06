"""
app/services/case_service.py

Business logic for case management.
Routes in api/v1/cases.py must not contain business logic — call these
functions instead.

Ticket: BE-CASES
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import log as audit_log
from app.core.audit import ACTION_CASE_CREATE, ACTION_NOTE_UPDATE
from app.core.exceptions import conflict, forbidden, not_found

logger = logging.getLogger(__name__)
from app.models._mixins import tombstone_value
from app.models.case import Case
from app.models.upload import Upload

if TYPE_CHECKING:
    from app.models.user import User
    from app.schemas.case import CaseCreate, CaseUpdateNotes


async def _attach_upload_counts(db: AsyncSession, cases: list[Case]) -> None:
    if not cases:
        return
    case_ids = [c.id for c in cases]
    rows = await db.execute(
        select(Upload.case_id, func.count().label("cnt"))
        .where(Upload.case_id.in_(case_ids), Upload.deleted_at.is_(None))
        .group_by(Upload.case_id)
    )
    counts = {row.case_id: row.cnt for row in rows}
    for c in cases:
        c.upload_count = counts.get(c.id, 0)  # type: ignore[attr-defined]


async def list_cases(
    db: AsyncSession,
    *,
    user: User,
    search: str | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Case], int]:
    """
    Return (cases, total) for the current user.

    Doctors see only their own active cases.
    Admins see all active cases.
    """
    q = select(Case).where(Case.deleted_at.is_(None))
    if user.role != "admin":
        q = q.where(Case.created_by == user.id)
    if search:
        q = q.where(Case.patient_code.ilike(f"%{search}%"))
    if status:
        q = q.where(Case.status == status)
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    rows = await db.scalars(
        q.order_by(Case.created_at.desc())
         .offset((page - 1) * page_size)
         .limit(page_size)
    )
    cases = list(rows)
    await _attach_upload_counts(db, cases)
    return cases, total


async def create(
    db: AsyncSession,
    *,
    owner: User,
    data: CaseCreate,
) -> Case:
    existing = await db.scalar(
        select(Case.id).where(Case.patient_code == data.patient_code)
    )
    if existing is not None:
        raise conflict(
            "A case with this patient code already exists.",
            error_code="PATIENT_CODE_TAKEN",
        )

    case = Case(created_by=owner.id, **data.model_dump())
    db.add(case)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise conflict(
            "A case with this patient code already exists.",
            error_code="PATIENT_CODE_TAKEN",
        )
    await audit_log(db, ACTION_CASE_CREATE, user_id=owner.id, resource_id=case.id)
    case.upload_count = 0  # type: ignore[attr-defined]
    return case


async def get_or_404(
    db: AsyncSession,
    *,
    case_id: uuid.UUID,
    user: User,
) -> Case:
    case = await db.get(Case, case_id)
    if not case or case.deleted_at is not None:
        raise not_found("Case")
    if user.role != "admin" and case.created_by != user.id:
        # Return 404 (not 403) so we don't leak the existence of cases owned by
        # other doctors. The authz failure is logged server-side for forensics.
        logger.warning(
            "authz.case.cross_user_denied user_id=%s case_id=%s owner_id=%s",
            user.id, case.id, case.created_by,
        )
        raise not_found("Case")
    await _attach_upload_counts(db, [case])
    return case


async def update(
    db: AsyncSession,
    *,
    case: Case,
    data: CaseUpdateNotes,
    user: User,
) -> Case:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(case, field, value)
    case.updated_at = datetime.now(timezone.utc)
    await db.flush()
    await audit_log(db, ACTION_NOTE_UPDATE, user_id=user.id, resource_id=case.id)
    await _attach_upload_counts(db, [case])
    return case


_PATIENT_CODE_MAX_LEN = 50


async def soft_delete(
    db: AsyncSession,
    *,
    case: Case,
    user: User,
) -> None:
    if case.patient_code is not None:
        case.patient_code = tombstone_value(
            case.patient_code, max_len=_PATIENT_CODE_MAX_LEN
        )
    await case.soft_delete(db)
    await db.flush()
