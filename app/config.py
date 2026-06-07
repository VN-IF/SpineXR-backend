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

    # ── CORS ─────────────────────────────────────────────────────────────────
    FRONTEND_URL: str = "http://localhost:3000"

    # ── Rate Limiting ─────────────────────────────────────────────────────────
    UPLOAD_RATE_LIMIT: str = "10/hour"
    LOGIN_RATE_LIMIT: str = "10/15minute"
    PASSWORD_RESET_RATE_LIMIT: str = "5/hour"

    # ── Seeding ───────────────────────────────────────────────────────────────
    # Set to true to insert sample users & cases on startup (dev only).
    SEED_DATA: bool = False


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance – call this everywhere instead of Settings()."""
    return Settings()


settings = get_settings()
