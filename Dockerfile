# ── Stage 1: builder ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

# System deps needed to compile psycopg2/asyncpg C extensions.
RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc \
        libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build

COPY requirements.txt .
RUN pip install --upgrade pip \
 && pip install --prefix=/install --no-cache-dir -r requirements.txt


# ── Stage 2: runtime ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

# Only the shared library — no compiler toolchain.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 \
    && rm -rf /var/lib/apt/lists/*

# Non-root user for least-privilege execution.
RUN groupadd --system spinexr && useradd --system --gid spinexr spinexr

WORKDIR /app

# Copy installed packages from builder stage.
COPY --from=builder /install /usr/local

# Copy application source.
COPY --chown=spinexr:spinexr . .

USER spinexr

EXPOSE 8000

# Healthcheck uses urllib from stdlib — no extra deps needed.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "\
import urllib.request, sys; \
r = urllib.request.urlopen('http://localhost:8000/health', timeout=4); \
sys.exit(0 if r.status == 200 else 1)"

# 2 workers for the container; scale horizontally via replicas rather than
# adding more workers per container (avoids shared memory issues with asyncpg).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
