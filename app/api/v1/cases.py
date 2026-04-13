"""
app/api/v1/cases.py

Ticket: BE-CASES  (assigned to: TBD)
─────────────────────────────────────────────────────────────────────────────
Endpoints to implement:
    GET    /v1/cases            – list cases for current user (paginated)
    POST   /v1/cases            – create a new case
    GET    /v1/cases/{id}       – get case detail (with uploads)
    PATCH  /v1/cases/{id}       – update patient_code / notes
    DELETE /v1/cases/{id}       – soft delete (set deleted_at)

Route responsibilities (do NOT put business logic here):
    1. Parse and validate request (FastAPI handles this via schemas)
    2. Call the appropriate service function
    3. Return the response schema

Service functions to call (app/services/case_service.py):
    case_service.list_cases(db, user=current_user, page=page, page_size=page_size)
    case_service.create(db, owner=current_user, data=body)
    case_service.get_or_404(db, case_id=id, user=current_user)
    case_service.update(db, case=case, data=body, user=current_user)
    case_service.soft_delete(db, case=case, user=current_user)

Schemas to create in app/schemas/case.py:
    CaseCreate   – patient_code (optional), notes (optional)
    CaseUpdate   – patient_code (optional), notes (optional)
    CaseOut      – id, created_by, patient_code, notes, created_at, updated_at
    CaseListResponse – items, total, page, page_size

Dependencies to import:
    from app.api.deps   import get_current_active_user
    from app.db.session import get_db
"""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.case import CaseCreate, CaseListResponse, CaseOut, CaseUpdateNotes
from app.services import case_service

router = APIRouter(prefix="/cases", tags=["cases"])


@router.get("", response_model=CaseListResponse)
async def list_cases(
    search: str | None = Query(None, max_length=50),
    status: str | None = Query(None, pattern="^(open|completed)$"),
    page: int = Query(1, ge=1),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    items, total = await case_service.list_cases(
        db, user=current_user, search=search, status=status, page=page
    )
    return CaseListResponse(items=items, total=total, page=page, page_size=20)


@router.post("", response_model=CaseOut, status_code=status.HTTP_201_CREATED)
async def create_case(
    body: CaseCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    case = await case_service.create(db, owner=current_user, data=body)
    return case


@router.get("/{case_id}", response_model=CaseOut)
async def get_case(
    case_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    case = await case_service.get_or_404(db, case_id=case_id, user=current_user)
    return case


@router.patch("/{case_id}", response_model=CaseOut)
async def update_case(
    case_id: uuid.UUID,
    body: CaseUpdateNotes,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    case = await case_service.get_or_404(db, case_id=case_id, user=current_user)
    case = await case_service.update(db, case=case, data=body, user=current_user)
    return case


@router.delete("/{case_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_case(
    case_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    case = await case_service.get_or_404(db, case_id=case_id, user=current_user)
    await case_service.soft_delete(db, case=case, user=current_user)
