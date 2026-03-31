"""
app/core/security.py  –  PLACEHOLDER (implement when auth ticket is picked up)

This module will contain all cryptographic helpers for JWT-based auth.
DO NOT implement business logic here yet — auth is intentionally deferred.

════════════════════════════════════════════════════════════════════════════════
FUNCTIONS TO IMPLEMENT
════════════════════════════════════════════════════════════════════════════════

hash_password(plain: str) -> str
    Use passlib CryptContext with bcrypt scheme.
    Example:
        from passlib.context import CryptContext
        _ctx = CryptContext(schemes=["bcrypt"], deprecated="auto")
        return _ctx.hash(plain)

verify_password(plain: str, hashed: str) -> bool
    Return _ctx.verify(plain, hashed).
    Constant-time — never compare with ==.

create_access_token(subject: str, role: str, extra: dict | None = None) -> str
    Build JWT payload:
        {"sub": subject, "role": role, "type": "access", "exp": ..., "iat": ...}
    Sign with settings.JWT_SECRET_KEY + settings.JWT_ALGORITHM.
    Expiry = now + ACCESS_TOKEN_EXPIRE_MINUTES minutes.

verify_access_token(token: str) -> dict
    Decode & validate JWT. Raise HTTPException 401 on any error
    (ExpiredSignatureError, InvalidTokenError, missing claims).
    Return the decoded payload dict.

create_refresh_token(user_id: str) -> tuple[str, str, datetime]
    Generate a secure random token (secrets.token_urlsafe(64)).
    Hash it with hashlib.sha256 for storage.
    Return (raw_token, token_hash, expires_at).
    Expiry = now + REFRESH_TOKEN_EXPIRE_DAYS days.

════════════════════════════════════════════════════════════════════════════════
HOW THESE PLUG INTO deps.py
════════════════════════════════════════════════════════════════════════════════

When you implement get_current_user() in app/api/deps.py:

    token = await oauth2_scheme(request)          # Bearer token from header
    payload = verify_access_token(token)           # raises 401 if invalid
    user = await db.get(User, uuid.UUID(payload["sub"]))
    if not user:
        raise HTTPException(401)
    return user

That single function change is all that's needed — no route files touched.

════════════════════════════════════════════════════════════════════════════════
IMPORTS YOU WILL NEED
════════════════════════════════════════════════════════════════════════════════

    import hashlib
    import secrets
    from datetime import datetime, timedelta, timezone

    import jwt
    from fastapi import HTTPException, status
    from passlib.context import CryptContext

    from app.config import settings
"""

# Nothing to export yet.
