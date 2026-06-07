# SpineXR Backend

FastAPI + PostgreSQL backend for the SpineXR clinical decision support system.

SpineXR helps radiologists read spine X-rays faster by automatically detecting
and localising common pathologies using YOLO. AI results are advisory only —
the physician retains full diagnostic responsibility.

---

## Architecture

```
spinexr-frontend  (Next.js)
       │  presigned URL / REST
spinexr-backend   (FastAPI + PostgreSQL)   ◄── this repo
       │  HTTP dispatch
spinexr-ai        (Python, Modal.com GPU)
```

**Upload flow:**

1. Doctor uploads image on frontend
2. Frontend requests a presigned POST URL from backend → uploads directly to S3
3. Frontend confirms upload → backend creates `InferenceRun` → dispatches to AI service
4. AI service runs YOLO → POSTs results to `/v1/internal/inference/callback`
5. Frontend polls `/v1/uploads/{id}/infer/latest` → renders bounding-box overlay

---

## Prerequisites

Make sure the following are installed before you begin:

| Tool | Version | Notes |
|------|---------|-------|
| Python | 3.11+ | [python.org](https://www.python.org/downloads/) |
| Docker Desktop | latest | Includes Compose v2 |
| Git | any | |
| make | any | macOS/Linux built-in; Windows: install via [Chocolatey](https://chocolatey.org/) (`choco install make`) or use [Git Bash](https://gitforwindows.org/) |

---

## Getting started (first time)

### 1. Clone the repository

```bash
git clone <repo-url> spinexr-backend
cd spinexr-backend
```

### 2. Create and activate a virtual environment

A local venv is used for running linters, tests, and Alembic **outside** Docker
(e.g. in your IDE or CI). The Docker stack runs its own isolated environment
and does not depend on this venv.

```bash
# Create the venv (run once)
python -m venv .venv

# Activate it
# macOS / Linux
source .venv/bin/activate

# Windows
.venv\Scripts\activate
```

### 3. Install Python dependencies

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure environment variables

```bash
cp .env.example .env
```

Open `.env` and fill in the values marked as required below. The defaults are
fine for local development with Docker; you only need real credentials for
AWS, Modal, and JWT.

| Variable | Required | Description |
|----------|----------|-------------|
| `APP_ENV` | | `development` (default) |
| `DEBUG` | | `true` (default) |
| `DATABASE_URL` | | Pre-filled for Docker Compose — leave as-is |
| `JWT_SECRET_KEY` | **yes** | Generate: `openssl rand -hex 32` |
| `JWT_ALGORITHM` | | `HS256` (default) |
| `AWS_ACCESS_KEY_ID` | **yes** | IAM user with S3 read/write access |
| `AWS_SECRET_ACCESS_KEY` | **yes** | Corresponding secret key |
| `AWS_REGION` | **yes** | e.g. `ap-southeast-1` |
| `S3_BUCKET_NAME` | **yes** | Bucket name for uploads |
| `SPINEXR_AI_URL` | **yes** | Modal `/predict` endpoint URL |
| `BACKEND_SERVICE_TOKEN` | **yes** | Bearer token backend → Modal |
| `BACKEND_CALLBACK_TOKEN` | **yes** | Bearer token Modal → backend callback |
| `FRONTEND_URL` | | `http://localhost:3000` (default) |
| `SMTP_HOST` / `SMTP_PORT` | | Pre-filled for MailHog — leave as-is |

> **Tip:** AWS and Modal credentials are only needed when you work on upload or
> inference features. For general backend development the stubbed auth and
> mocked S3/dispatch in tests mean you can leave them as placeholder values.

### 5. Start the Docker stack

```bash
make dev
```

This builds the Docker image and starts three containers:

| Container | Purpose | Local URL |
|-----------|---------|-----------|
| `backend` | FastAPI app (hot-reload) | http://localhost:8000 |
| `db` | PostgreSQL 16 | localhost:5433 |
| `mailhog` | Local SMTP + web UI | http://localhost:8025 |

> **Do not use `make dev-seed` on a fresh database.** Seeding runs inside the
> app's startup lifespan and will crash with `relation "users" does not exist`
> if migrations have not been applied yet. Run migrations first (step 6), then
> start with seed data if you want it (step 7).

### 6. Run database migrations

```bash
make migrate
```

This applies the initial migration which creates all six tables (`users`,
`refresh_tokens`, `cases`, `uploads`, `inference_runs`, `audit_logs`).

### 7. (Optional) Load sample data

To populate the database with sample users and cases, restart the backend with
`SEED_DATA=true`:

```bash
SEED_DATA=true docker compose up -d
```

Or equivalently use `make dev-seed` now that migrations have been applied.
Sample credentials are listed in [app/db/seed.py](app/db/seed.py).

### 8. Verify the setup

```bash
curl http://localhost:8000/health
# → {"status":"ok","env":"development"}
```

Open [http://localhost:8000/docs](http://localhost:8000/docs) to browse the
interactive API docs.

---

## One-command bootstrap (alternative to steps 5–7)

If you prefer, after completing steps 1–4 you can run:

```bash
make setup          # stack + migrations, no sample data
make setup-seed     # stack + migrations + sample data
```

Both copy `.env.example` → `.env` (if not already done), start the stack, wait
for the database to be ready, and apply migrations in the correct order.
`setup-seed` additionally restarts the backend with `SEED_DATA=true` *after*
migrations have run.

---

## Common commands

```bash
make dev              # start / rebuild stack
make dev-seed         # start stack and populate with seed data
make stop             # stop containers (volumes are kept)
make logs             # tail logs from all services
make shell            # open a shell inside the backend container

make migrate          # alembic upgrade head
make migrate-rollback # alembic downgrade -1
make migrate-history  # show applied migration history
make migrate-new MSG="add column X to uploads"  # autogenerate a new revision

make lint             # ruff check (no auto-fix)
make format           # ruff format + fix imports
make test             # run the full test suite
make test-cov         # pytest + HTML coverage report (htmlcov/index.html)
```

---

## Running tests locally (without Docker)

Make sure your venv is active and a PostgreSQL instance is reachable. The test
suite uses a separate `spinexr_test` database and rolls back every test inside a
savepoint, so it is safe to run against a shared local server.

```bash
# Activate venv if not already active
source .venv/bin/activate          # macOS/Linux
# .venv\Scripts\Activate.ps1       # Windows PowerShell

# Point at your test database (port 5433 is the host-side mapping in docker-compose.yml)
export DATABASE_URL=postgresql+asyncpg://spinexr:spinexr@localhost:5433/spinexr_test

# Run tests
pytest -v

# With coverage
pytest --cov=app --cov-report=term-missing -v
```

> The Docker Compose `db` container is the easiest way to have PostgreSQL
> available locally. Start it with `make dev` before running tests outside
> Docker.

---

## Project structure

```
app/
├── main.py              # FastAPI app factory, middleware, exception handlers
├── config.py            # pydantic-settings (all env vars)
├── api/
│   ├── deps.py          # Auth dependency injection (stub → real JWT)
│   └── v1/             # HTTP layer only — no business logic here
│       ├── auth.py      # BE-AUTH ticket
│       ├── cases.py     # BE-CASES ticket
│       ├── uploads.py   # BE-UPLOADS ticket
│       ├── inference.py # BE-INFERENCE ticket
│       ├── internal.py  # BE-INTERNAL ticket (AI callback)
│       └── admin.py     # BE-ADMIN ticket
├── services/           # Business logic — called by routes
│   ├── auth_service.py      # register, login, token refresh, logout
│   ├── case_service.py      # list, create, get, update, soft-delete
│   ├── upload_service.py    # presign, confirm, list, get, delete
│   ├── inference_service.py # trigger, get_latest, get, handle_callback
│   └── admin_service.py     # user management, audit log viewer
├── core/               # Stateless utilities — no DB writes except audit.py
│   ├── audit.py         # Audit log service (silent-fail)
│   ├── exceptions.py    # HTTP exception helpers
│   ├── inference.py     # AI service HTTP client (dispatch only)
│   ├── middleware.py    # Request logging (JSON, X-Request-ID)
│   ├── ratelimit.py     # slowapi limiter + presets
│   ├── security.py      # Auth crypto helpers (placeholder)
│   └── storage.py       # S3 service layer
├── models/              # SQLAlchemy ORM models (6 tables)
│   └── _mixins.py       # SoftDeleteMixin — declarative soft-delete cascade
├── schemas/             # Pydantic I/O schemas
└── db/
    ├── session.py       # Async engine, Base, get_db
    └── migrations/      # Alembic env + versions
tests/
└── conftest.py          # Fixtures: DB session, HTTP clients, S3/dispatch mocks
```

### Architecture layers

```
api/v1/      →  services/  →  core/ + models/
(HTTP)          (business)     (utilities + ORM)
```

- **`api/v1/`** — parse request, call one service function, return response schema. No SQL, no S3 calls, no business rules.
- **`services/`** — all business logic lives here. Functions are plain async, no FastAPI imports. Each service function maps to one meaningful operation (e.g. `case_service.create`).
- **`core/`** — stateless helpers that services call: S3 operations, audit logging, exception factories, rate limiter config.

When implementing a ticket, read the docstring in the relevant `api/v1/` file — it lists exactly which service functions to call and which schemas to create.

---

## Soft delete

Models that support soft delete inherit `SoftDeleteMixin` from
[app/models/_mixins.py](app/models/_mixins.py). The mixin provides:

- A `deleted_at: datetime | None` column (nullable, indexed).
- An async `soft_delete(db)` method that sets `deleted_at = now()` and
  recursively cascades to any relationships listed in
  `__soft_delete_cascades__`. Already-deleted rows are skipped (idempotent),
  and every row in one cascade shares the same timestamp.

```python
class Case(SoftDeleteMixin, Base):
    __soft_delete_cascades__ = ("uploads",)

class Upload(SoftDeleteMixin, Base):
    __soft_delete_cascades__ = ()   # leaf — nothing below to cascade to
```

Service layer just calls `await case.soft_delete(db)` — the mixin walks the
tree. Queries must still filter with `WHERE deleted_at IS NULL` to exclude
deleted rows. `Base` inherits `AsyncAttrs` so the mixin can lazy-load
relationships inside an async session.

To add soft delete to a new model: inherit the mixin, declare cascades (if
any), and no migration is needed beyond the `deleted_at` column (which the
mixin adds automatically via autogenerate).

---

## Auth (current state)

Auth is **stubbed** — every request is treated as `DEV_USER` (admin role,
UUID `00000000-0000-0000-0000-000000000001`). All routes work out of the box
without a JWT.

To implement real JWT auth later, **only change `get_current_user()`** in
[app/api/deps.py](app/api/deps.py). No route file needs to be touched.
See the docstrings in `deps.py` and `core/security.py` for the exact
implementation plan.

---

## Adding a new migration

```bash
# 1. Edit or add a model under app/models/
# 2. Autogenerate the migration
make migrate-new MSG="add column notes to cases"

# 3. Review the generated file in app/db/migrations/versions/
# 4. Apply it
make migrate
```

---

## Troubleshooting

**`make dev` fails — port already in use**

```bash
# Check what is using port 8000 or 5433
lsof -i :8000     # macOS/Linux
netstat -ano | findstr :8000   # Windows
```

**Database connection refused when running tests outside Docker**

Make sure the `db` container is running (`make dev`) or that you have a local
PostgreSQL instance listening on port 5433 with the `spinexr` user and password.

**`ModuleNotFoundError` when running pytest**

Ensure your venv is activated and dependencies are installed:

```bash
source .venv/bin/activate
pip install -r requirements.txt
```

**`alembic upgrade head` fails with "table already exists"**

The initial migration was likely applied manually. Check the current state:

```bash
make migrate-history
```

If the revision is already marked as applied, the database is up to date.
