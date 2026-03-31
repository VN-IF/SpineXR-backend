"""
app/api/v1/auth.py

Ticket: BE-AUTH  (assigned to: TBD)
─────────────────────────────────────────────────────────────────────────────
Endpoints to implement:
    POST  /v1/auth/register  – create account
    POST  /v1/auth/login     – email + password → access + refresh tokens
    POST  /v1/auth/refresh   – rotate refresh token
    POST  /v1/auth/logout    – revoke refresh token
    GET   /v1/auth/me        – return current user profile

Route responsibilities (do NOT put business logic here):
    1. Parse and validate request (FastAPI handles this via schemas)
    2. Call the appropriate service function
    3. Return the response schema

Service functions to call (app/services/auth_service.py):
    auth_service.register(db, data=body)
    auth_service.login(db, email=body.email, password=body.password)
    auth_service.refresh(db, raw_token=body.refresh_token)
    auth_service.logout(db, raw_token=body.refresh_token)
    # /me just returns current_user directly — no service call needed

Schemas to create in app/schemas/auth.py:
    RegisterRequest  – email (EmailStr), full_name, password (min 8 chars)
    LoginRequest     – email (EmailStr), password
    TokenResponse    – access_token, refresh_token, token_type="bearer"
    RefreshRequest   – refresh_token (str)
    LogoutRequest    – refresh_token (str)

Rate limiting:
    Apply @limiter.limit(LOGIN_LIMIT) on /login.
    The route must accept `request: Request` as first param when using the decorator.

Dependencies to import:
    from app.api.deps       import get_current_active_user
    from app.db.session     import get_db
    from app.core.ratelimit import limiter, LOGIN_LIMIT
"""

from fastapi import APIRouter

router = APIRouter(prefix="/auth", tags=["auth"])

# TODO: implement endpoints (ticket BE-AUTH)
