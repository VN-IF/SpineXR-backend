"""
app/api/v1/admin.py

Ticket: BE-ADMIN  (assigned to: TBD)
─────────────────────────────────────────────────────────────────────────────
Admin-only endpoints for user management.  All routes require require_admin().

Endpoints to implement:
    GET    /v1/admin/users              – paginated user list
    POST   /v1/admin/users             – invite / create user
    GET    /v1/admin/users/{id}        – get user detail
    PATCH  /v1/admin/users/{id}/role   – change role (doctor ↔ admin)
    PATCH  /v1/admin/users/{id}/deactivate  – deactivate account
    GET    /v1/admin/audit-logs        – paginated audit log viewer

Route responsibilities (do NOT put business logic here):
    1. Parse and validate request (FastAPI handles this via schemas)
    2. Call the appropriate service function
    3. Return the response schema

Service functions to call (app/services/admin_service.py):
    admin_service.list_users(db, page=page, page_size=page_size)
    admin_service.create_user(db, data=body)
    admin_service.get_user_or_404(db, user_id=id)
    admin_service.update_role(db, user=user, data=body)
    admin_service.deactivate(db, user=user)
    admin_service.list_audit_logs(db, page=page, page_size=page_size)

Pagination convention (use across all list endpoints):
    Query params: page: int = 1, page_size: int = 20 (max 100)
    Response: UserListResponse(items=[...], total=N, page=1, page_size=20)

Dependencies to import:
    from app.api.deps    import require_admin
    from app.db.session  import get_db
    from app.schemas.user import UserOut, UserInviteRequest, UserUpdateRoleRequest, UserListResponse
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.db.session import get_db
from app.models.user import User
from app.schemas.case import CaseListResponse
from app.services import case_service

router = APIRouter(prefix="/admin", tags=["admin"])

# TODO: implement endpoints (ticket BE-ADMIN)


@router.get("/cases", response_model=CaseListResponse)
async def admin_list_cases(
    page: int = Query(1, ge=1),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    items, total = await case_service.list_cases(db, user=current_user, page=page)
    return CaseListResponse(items=items, total=total, page=page, page_size=20)
