"""
app/main.py

FastAPI application factory.

Startup/shutdown handled via lifespan context manager (preferred over
deprecated @app.on_event).  Docs are hidden in production.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pythonjsonlogger import jsonlogger
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.api.v1 import admin, auth, cases, inference, internal, trial, uploads
from app.config import settings
from app.core.middleware import RequestLoggingMiddleware
from app.core.ratelimit import limiter
from app.db.seed import seed_database


# ── Logging setup ─────────────────────────────────────────────────────────────
def _configure_logging() -> None:
    handler = logging.StreamHandler()
    formatter = jsonlogger.JsonFormatter(
        fmt="%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.DEBUG if settings.DEBUG else logging.INFO)

    # Suppress uvicorn's default access log — RequestLoggingMiddleware replaces it.
    logging.getLogger("uvicorn.access").propagate = False


_configure_logging()
logger = logging.getLogger(__name__)


async def _rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    response = JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={
            "detail": {
                "message": f"Rate limit exceeded: {exc.detail}",
                "error_code": "RATE_LIMIT_EXCEEDED",
            },
        },
    )
    try:
        response = request.app.state.limiter._inject_headers(
            response, request.state.view_rate_limit
        )
    except Exception:
        pass
    return response


# ── Lifespan ──────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ARG001
    logger.info("SpineXR backend starting", extra={"env": settings.APP_ENV})
    if settings.SEED_DATA:
        logger.info("seed: SEED_DATA=true, seeding sample data…")
        await seed_database()
    yield
    logger.info("SpineXR backend shutting down")


# ── App factory ───────────────────────────────────────────────────────────────
def create_app() -> FastAPI:
    is_production = settings.APP_ENV == "production"

    app = FastAPI(
        title="SpineXR API",
        version="0.1.0",
        description="Clinical Decision Support – spine X-ray AI assistance",
        lifespan=lifespan,
        # Hide interactive docs in production to reduce attack surface.
        docs_url=None if is_production else "/docs",
        redoc_url=None if is_production else "/redoc",
        openapi_url=None if is_production else "/openapi.json",
    )

    # ── Rate limiter state ────────────────────────────────────────────────────
    app.state.limiter = limiter

    # ── Middleware (order matters: outermost wraps first) ─────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.FRONTEND_URL],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(SlowAPIMiddleware)

    # ── Exception handlers ────────────────────────────────────────────────────
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        logger.exception(
            "Unhandled exception",
            extra={"path": request.url.path, "error": str(exc)},
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "detail": {
                    "message": "An internal error occurred.",
                    "error_code": "INTERNAL_ERROR",
                },
            },
        )

    # ── Health check (no auth, no rate limit) ─────────────────────────────────
    @app.get("/health", tags=["ops"], include_in_schema=False)
    async def health() -> dict:
        return {"status": "ok", "env": settings.APP_ENV}

    # ── API routers ───────────────────────────────────────────────────────────
    prefix = "/v1"
    app.include_router(auth.router, prefix=prefix)
    app.include_router(cases.router, prefix=prefix)
    app.include_router(uploads.router, prefix=prefix)
    app.include_router(uploads.uploads_router, prefix=prefix)
    app.include_router(inference.router, prefix=prefix)
    app.include_router(internal.router, prefix=prefix)
    app.include_router(admin.router, prefix=prefix)
    app.include_router(trial.router, prefix=prefix)

    return app


app = create_app()
