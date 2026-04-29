"""
app/api/v1/admin.py

Ticket: BE-ADMIN
─────────────────────────────────────────────────────────────────────────────
Admin-only endpoints for user management.  All routes require require_admin().

Endpoints:
    GET    /v1/admin/users                  – paginated user list
    POST   /v1/admin/users                  – invite / create user
    GET    /v1/admin/users/{id}             – get user detail
    PATCH  /v1/admin/users/{id}/role        – change role (doctor ↔ admin)
    PATCH  /v1/admin/users/{id}/deactivate  – deactivate account
    PATCH  /v1/admin/users/{id}/activate    – activate account
    GET    /v1/admin/audit-logs             – paginated audit log viewer

Route responsibilities (do NOT put business logic here):
    1. Parse and validate request (FastAPI handles this via schemas)
    2. Call the appropriate service function
    3. Return the response schema
"""

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.core.ratelimit import INVITE_LIMIT, limiter
from app.db.session import get_db
from app.models.user import User
from app.schemas.audit_log import AuditLogListResponse, AuditLogOut
from app.schemas.case import CaseListResponse
from app.schemas.user import (
    UserInviteRequest,
    UserListResponse,
    UserOut,
    UserUpdateRoleRequest,
)
from app.services import admin_service, case_service

router = APIRouter(prefix="/admin", tags=["admin"])


# ── Cases (admin view) ───────────────────────────────────────────────────────


@router.get("/cases", response_model=CaseListResponse)
async def admin_list_cases(
    page: int = Query(1, ge=1),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    items, total = await case_service.list_cases(db, user=current_user, page=page)
    return CaseListResponse(items=items, total=total, page=page, page_size=20)


# ── Users ────────────────────────────────────────────────────────────────────


@router.get("/users", response_model=UserListResponse)
async def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    role: str | None = Query(None, pattern=r"^(doctor|admin)$"),
    is_active: bool | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> UserListResponse:
    items, total = await admin_service.list_users(
        db,
        role=role,
        is_active=is_active,
        page=page,
        page_size=page_size,
    )
    return UserListResponse(items=items, total=total, page=page, page_size=page_size)


@router.post("/users", response_model=UserOut, status_code=201)
@limiter.limit(INVITE_LIMIT)
async def invite_user(
    request: Request,
    body: UserInviteRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> User:
    return await admin_service.create_user(db, data=body, current_user=current_user)


@router.get("/users/{user_id}", response_model=UserOut)
async def get_user(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> User:
    return await admin_service.get_user_or_404(db, user_id=user_id)


@router.patch("/users/{user_id}/role", response_model=UserOut)
async def update_user_role(
    user_id: uuid.UUID,
    body: UserUpdateRoleRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> User:
    user = await admin_service.get_user_or_404(db, user_id=user_id)
    return await admin_service.update_role(
        db, user=user, data=body, current_user=current_user
    )


@router.patch("/users/{user_id}/deactivate", response_model=UserOut)
async def deactivate_user(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> User:
    user = await admin_service.get_user_or_404(db, user_id=user_id)
    return await admin_service.deactivate(db, user=user, current_user=current_user)


@router.patch("/users/{user_id}/activate", response_model=UserOut)
async def activate_user(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> User:
    user = await admin_service.get_user_or_404(db, user_id=user_id)
    return await admin_service.activate(db, user=user, current_user=current_user)


# ── Audit logs ───────────────────────────────────────────────────────────────


@router.get("/audit-logs", response_model=AuditLogListResponse)
async def list_audit_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> AuditLogListResponse:
    items, total = await admin_service.list_audit_logs(
        db, page=page, page_size=page_size
    )
    return AuditLogListResponse(
        items=[AuditLogOut.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )
