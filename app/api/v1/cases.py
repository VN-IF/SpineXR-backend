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

from fastapi import APIRouter

router = APIRouter(prefix="/cases", tags=["cases"])

# TODO: implement endpoints (ticket BE-CASES)
