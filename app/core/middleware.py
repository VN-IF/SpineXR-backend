"""
app/core/middleware.py

Request logging middleware.

Every request is logged as a structured JSON line containing:
    request_id, user_id, method, path, status_code, duration_ms

The request_id is also attached to the response as X-Request-ID so
clients can correlate logs with error reports.

The current request_id is accessible anywhere in the call stack via:
    from app.core.middleware import get_request_id
    rid = get_request_id()
"""

import logging
import time
import uuid
from contextvars import ContextVar

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger(__name__)

# ── ContextVar ────────────────────────────────────────────────────────────────
_request_id_var: ContextVar[str] = ContextVar("request_id", default="")

SKIP_PATHS = {"/health", "/favicon.ico"}


def get_request_id() -> str:
    """Return the request_id for the currently-executing async task."""
    return _request_id_var.get()


# ── Middleware ─────────────────────────────────────────────────────────────────
class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.url.path in SKIP_PATHS:
            return await call_next(request)

        request_id = str(uuid.uuid4())
        token = _request_id_var.set(request_id)

        start = time.perf_counter()
        try:
            response: Response = await call_next(request)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 1)
            _request_id_var.reset(token)

        # Best-effort: extract user_id set by deps.py on the request state.
        user_id: str | None = getattr(request.state, "user_id", None)

        logger.info(
            "request",
            extra={
                "request_id": request_id,
                "user_id": user_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )

        response.headers["X-Request-ID"] = request_id
        return response
