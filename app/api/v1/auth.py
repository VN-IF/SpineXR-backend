"""
app/api/v1/auth.py

Authentication endpoints: login, token refresh, logout.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from slowapi.util import get_remote_address
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.config import settings
from app.core.ratelimit import (
    INVITE_ACCEPT_LIMIT,
    LOGIN_LIMIT,
    PASSWORD_RESET_LIMIT,
    check_login_failure_rate,
    limiter,
    record_login_failure,
)
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (
    InviteAcceptRequest,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    PasswordResetConfirm,
    PasswordResetRequest,
    RefreshRequest,
    TokenResponse,
)
from app.schemas.user import UserOut
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
async def login(
    request: Request,
    body: LoginRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    ip = get_remote_address(request)
    check_login_failure_rate(ip)
    try:
        access_token, refresh_token = await auth_service.login(
            db, email=body.email, password=body.password
        )
    except HTTPException as exc:
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            record_login_failure(ip)
        raise
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    body: RefreshRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    access_token, refresh_token = await auth_service.refresh(db, raw_token=body.refresh_token)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/logout", status_code=204)
async def logout(
    body: LogoutRequest,
    db: AsyncSession = Depends(get_db),
) -> None:
    await auth_service.logout(db, raw_token=body.refresh_token)


@router.get("/me", response_model=UserOut)
async def me(
    current_user: User = Depends(get_current_active_user),
) -> User:
    return current_user


@router.post("/password-reset/request", response_model=MessageResponse)
@limiter.limit(PASSWORD_RESET_LIMIT)
async def password_reset_request(
    request: Request,
    body: PasswordResetRequest,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    await auth_service.request_password_reset(db, email=body.email)
    return MessageResponse(message="If this email is registered, a reset link has been sent.")


@router.post("/password-reset/confirm", response_model=MessageResponse)
@limiter.limit(PASSWORD_RESET_LIMIT)
async def password_reset_confirm(
    request: Request,
    body: PasswordResetConfirm,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    await auth_service.confirm_password_reset(db, token=body.token, new_password=body.new_password)
    return MessageResponse(message="Password reset successful.")


@router.post("/invite/accept", response_model=MessageResponse)
@limiter.limit(INVITE_ACCEPT_LIMIT)
async def invite_accept(
    request: Request,
    body: InviteAcceptRequest,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    await auth_service.accept_invite(db, token=body.token, password=body.password)
    return MessageResponse(message="Invitation accepted. You can now log in.")
