"""
app/core/ratelimit.py

Centralised rate-limiter setup using slowapi.

HOW TO USE IN ROUTE FILES
─────────────────────────
1. Import the limiter and the preset you need:

       from app.core.ratelimit import limiter, UPLOAD_LIMIT, LOGIN_LIMIT

2. Decorate the route.  The route MUST accept `request: Request` as a
   parameter — slowapi reads the client IP from it:

       from fastapi import Request
       from app.core.ratelimit import limiter, LOGIN_LIMIT

       @router.post("/login")
       @limiter.limit(LOGIN_LIMIT)
       async def login(request: Request, body: LoginRequest, ...):
           ...

3. The SlowAPIMiddleware registered in main.py handles 429 responses
   automatically — you don't need to catch RateLimitExceeded yourself.

WHY request: Request IS REQUIRED
──────────────────────────────────
slowapi inspects the raw Starlette Request object to extract the client
IP via get_remote_address().  If the parameter is missing slowapi raises
a RuntimeError at call time, not at import time — so the test will pass
but production will crash on the first decorated hit.
"""

import time
from collections import defaultdict

import jwt
from fastapi import HTTPException, Request, status
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import settings

limiter = Limiter(key_func=get_remote_address)

# Preset strings loaded from settings so they can be changed via env vars.
UPLOAD_LIMIT: str = settings.UPLOAD_RATE_LIMIT          # default "10/hour"
LOGIN_LIMIT: str = settings.LOGIN_RATE_LIMIT            # default "10/15minute"
PASSWORD_RESET_LIMIT: str = settings.PASSWORD_RESET_RATE_LIMIT  # default "5/hour"
INVITE_LIMIT: str = "20/hour"
INVITE_ACCEPT_LIMIT: str = "5/hour"
TRIAL_INFER_LIMIT: str = settings.TRIAL_INFER_RATE_LIMIT
TRIAL_CHAT_LIMIT: str = settings.TRIAL_CHAT_RATE_LIMIT
TRIAL_REPORT_LIMIT: str = settings.TRIAL_REPORT_RATE_LIMIT
TRIAL_FEEDBACK_LIMIT: str = settings.TRIAL_FEEDBACK_RATE_LIMIT


def get_upload_rate_limit_key(request: Request) -> str:
    """Key function for upload presign rate limit — scoped per authenticated user."""
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        token = auth[7:]
        try:
            payload = jwt.decode(
                token,
                settings.JWT_SECRET_KEY,
                algorithms=[settings.JWT_ALGORITHM],
            )
            if payload.get("type") == "access":
                if sub := payload.get("sub"):
                    return f"user:{sub}"
        except Exception:
            pass
    return get_remote_address(request)


# ── Failed-login in-memory tracker (per IP, 10 failures / 15 min) ─────────────
_login_failures: dict[str, list[float]] = defaultdict(list)
_LOGIN_FAILURE_MAX = 10
_LOGIN_FAILURE_WINDOW = 15 * 60  # seconds


def check_login_failure_rate(ip: str) -> None:
    """Raise 429 if this IP has exceeded the failed-login threshold."""
    now = time.monotonic()
    cutoff = now - _LOGIN_FAILURE_WINDOW
    _login_failures[ip] = [t for t in _login_failures[ip] if t > cutoff]
    if len(_login_failures[ip]) >= _LOGIN_FAILURE_MAX:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "message": "Too many failed login attempts. Try again in 15 minutes.",
                "error_code": "RATE_LIMIT_EXCEEDED",
            },
        )


def record_login_failure(ip: str) -> None:
    """Record a failed login attempt for the given IP."""
    _login_failures[ip].append(time.monotonic())
