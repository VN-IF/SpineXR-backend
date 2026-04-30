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
