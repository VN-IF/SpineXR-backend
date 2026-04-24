"""
app/api/deps.py

Dependency injection hub.  This is the ONLY file that needs to change when
real JWT auth is implemented — no route files should be touched.
"""

import uuid

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import forbidden
from app.core.security import verify_access_token
from app.db.session import get_db
from app.models.user import User

# ── DEV_USER stub ─────────────────────────────────────────────────────────────
# Kept for test fixtures that reference it directly (e.g. conftest.py seed user).
_DEV_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000010")

DEV_USER = User(
    id=_DEV_USER_ID,
    email="admin@spinexr.local",
    hashed_password="",
    full_name="SpineXR Admin",
    role="admin",
    is_active=True,
)

# ── Bearer scheme ─────────────────────────────────────────────────────────────
# HTTPBearer renders a simple "paste token" dialog in Swagger UI, which works
# correctly with our JSON-body login endpoint (unlike OAuth2PasswordBearer
# which submits form data and bypasses our /login route).
_bearer = HTTPBearer(auto_error=False)

_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


# ── Core dependency ───────────────────────────────────────────────────────────

async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Verify Bearer JWT and return the corresponding User row."""
    if credentials is None:
        raise _UNAUTHORIZED
    payload = verify_access_token(credentials.credentials)
    user = await db.get(User, uuid.UUID(payload["sub"]))
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


# ── Derived dependencies (DO NOT change these) ────────────────────────────────

async def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Raise 403 if the user account is deactivated."""
    if not current_user.is_active:
        raise forbidden("Your account is deactivated.")
    return current_user


async def require_admin(
    current_user: User = Depends(get_current_active_user),
) -> User:
    """Raise 403 if the user does not have the 'admin' role."""
    if current_user.role != "admin":
        raise forbidden("Admin access required.")
    return current_user
