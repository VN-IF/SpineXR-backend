"""
app/config.py

Application settings loaded from environment variables / .env file.
Uses pydantic-settings so every value is validated at startup.
"""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── App ──────────────────────────────────────────────────────────────────
    APP_ENV: Literal["development", "staging", "production", "test"] = "development"
    DEBUG: bool = False

    # ── Database ─────────────────────────────────────────────────────────────
    DATABASE_URL: str = "postgresql+asyncpg://spinexr:spinexr@localhost:5432/spinexr"

    # ── JWT ──────────────────────────────────────────────────────────────────
    JWT_SECRET_KEY: str = "changeme"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # ── AWS / S3 ─────────────────────────────────────────────────────────────
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    AWS_REGION: str = "eu-west-3"
    S3_BUCKET_NAME: str = "spinexr-dev"
    S3_PRESIGN_EXPIRE_SECONDS: int = 900

    # ── AI Service ───────────────────────────────────────────────────────────
    SPINEXR_AI_URL: str = "http://localhost:8001"
    BACKEND_SERVICE_TOKEN: str = ""        # backend → Modal /predict auth
    BACKEND_CALLBACK_TOKEN: str = ""       # Modal → backend callback auth
    AI_INFERENCE_TIMEOUT_SECONDS: int = 90
    # Canonical public base URL Modal uses to call back. Always set in any
    # environment where Modal is the real cloud AI service (staging/prod, or
    # local dev tunnelled via ngrok/cloudflared). Falls back to request.base_url
    # when empty — only safe when the AI caller is on the same network as the
    # backend (local fake_ai.py) or behind a proxy that correctly forwards
    # Host / X-Forwarded-Proto headers.
    BACKEND_PUBLIC_URL: str = ""

    # ── SMTP / Email ─────────────────────────────────────────────────────────
    SMTP_HOST: str = "localhost"
    SMTP_PORT: int = 1025
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    EMAIL_FROM: str = "noreply@spinexr.local"
    # Transport security. Defaults suit the MailHog dev server (plaintext :1025).
    # Real providers need one of these on: STARTTLS for port 587, implicit TLS
    # for port 465. Set SMTP_STARTTLS=true in staging/prod .env.
    SMTP_STARTTLS: bool = False
    SMTP_USE_TLS: bool = False

    # ── CORS ─────────────────────────────────────────────────────────────────
    FRONTEND_URL: str = "http://localhost:3000"

    # ── Rate Limiting ─────────────────────────────────────────────────────────
    UPLOAD_RATE_LIMIT: str = "10/hour"
    LOGIN_RATE_LIMIT: str = "10/15minute"
    PASSWORD_RESET_RATE_LIMIT: str = "5/hour"
    TRIAL_INFER_RATE_LIMIT: str = "20/hour"
    TRIAL_CHAT_RATE_LIMIT: str = "60/hour"
    TRIAL_REPORT_RATE_LIMIT: str = "20/hour"
    TRIAL_FEEDBACK_RATE_LIMIT: str = "10/hour"

    # ── Trial (Phase 1) Agent service ───────────────────────────────────────────
    # See PHASE1_BACKEND.md §4. Local dev note: fake_ai.py already binds :8001,
    # so a local fake agent script must run on a different port and
    # AGENT_SERVICE_URL overridden accordingly in .env.
    AGENT_SERVICE_URL: str = "http://localhost:8001"
    AGENT_SERVICE_TOKEN: str = ""
    AGENT_CHAT_TIMEOUT_SECONDS: int = 60
    AGENT_REPORT_TIMEOUT_SECONDS: int = 30

    # Grace period /v1/trial/infer waits for the AI callback to resolve
    # trial_registry AFTER dispatch_inference() already returned True. Per the
    # Modal contract the callback fires before dispatch returns, so this only
    # covers a race/contract-violation, not the AI's actual inference time.
    TRIAL_SYNC_WAIT_SECONDS: float = 10.0

    # ── Seeding ───────────────────────────────────────────────────────────────
    # Set to true to insert sample users & cases on startup (dev only).
    SEED_DATA: bool = False


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance – call this everywhere instead of Settings()."""
    return Settings()


settings = get_settings()
