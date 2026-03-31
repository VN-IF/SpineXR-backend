"""
app/api/deps.py

Dependency injection hub.  This is the ONLY file that needs to change when
real JWT auth is implemented — no route files should be touched.

Current state: DEV_USER stub
─────────────────────────────
get_current_user() returns a hardcoded admin User so all routes work out of
the box during development without a running auth service.

How to implement real auth (future)
─────────────────────────────────────
1. Add OAuth2PasswordBearer at the top:

       oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/v1/auth/login")

2. Replace the body of get_current_user() with:

       token: str = Depends(oauth2_scheme)
       # 1. verify_access_token(token) → raises 401 on bad/expired token
       payload = verify_access_token(token)
       # 2. Load user from DB
       user = await db.get(User, uuid.UUID(payload["sub"]))
       if not user:
           raise HTTPException(status_code=401, detail="User not found")
       return user

3. That's it.  get_current_active_user and require_admin are already correct.

Do NOT change the function signatures — FastAPI resolves dependencies by
the parameter types, not by name.
"""

import uuid

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import forbidden
from app.db.session import get_db
from app.models.user import User

# ── DEV_USER stub ─────────────────────────────────────────────────────────────
# Matches seed user admin@spinexr.local (app/db/seed.py) so FK constraints
# on cases.created_by are satisfied when SEED_DATA=true.
_DEV_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000010")

DEV_USER = User(
    id=_DEV_USER_ID,
    email="admin@spinexr.local",
    hashed_password="",         # not used — auth is stubbed
    full_name="SpineXR Admin",
    role="admin",
    is_active=True,
)


# ── Core dependency ───────────────────────────────────────────────────────────

async def get_current_user(
    # TODO: when implementing real auth, add:
    #   token: str = Depends(oauth2_scheme)
    # and replace the return statement with JWT verification + DB lookup.
    db: AsyncSession = Depends(get_db),  # noqa: ARG001  (used by real impl)
) -> User:
    """
    Return the authenticated user for the current request.

    STUB: always returns DEV_USER.
    REAL: verify Bearer JWT → query DB → return User row.
    """
    return DEV_USER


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
