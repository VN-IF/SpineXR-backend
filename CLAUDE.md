## Build & Development Commands
- **Start Environment**: `make dev` (FastAPI, Postgres, MailHog)
- **Stop Environment**: `make stop`
- **Install Dependencies**: `pip install -r requirements.txt`
- **Database Migrations**:
  - Apply: `make migrate`
  - Create: `make migrate-new MSG="description"`
  - Rollback: `make migrate-rollback`
  - History: `make migrate-history`
- **Testing**:
  - Run all: `make test`
  - Specific file: `pytest tests/path_to_test.py`
  - Coverage: `make test-cov`

## Critical Development Rules (Skeleton Phase)
- **NO LINTING/FORMATTING**: Do not run `ruff`, `black`, `isort`, or any `make format/lint` commands.
- **PRESERVE IMPORTS**: Do not remove unused imports or variables. They are intentional placeholders for the architectural skeleton.
- **MANUAL CODE ONLY**: When editing, only modify the specific logic requested. Do not attempt to "optimize" or "clean up" the surrounding file. All comments, docstrings, and structure must be in english and preserved as-is.
- **Skeleton Phase** means the foundational structure is being laid — all route/service/schema stubs must exist before being filled in.

## Architecture & Patterns
- **Layered Structure**: Maintain the strict separation of concerns:
  1. `api/v1/`: HTTP entry points. Parse input -> Call Service -> Return Schema.
  2. `services/`: Core business logic. Pure async Python.
  3. `core/` & `models/`: Utilities (S3, Audit) and SQLAlchemy ORM models.
- **Database**: Use SQLAlchemy 2.0 async patterns via `db: AsyncSession`.
- **Schemas**: Use Pydantic V2 models in `app/schemas/`.
- **Auth**: **Implemented**. JWT Bearer via `app/api/deps.py` — `get_current_user()` verifies HS256 access token, `get_current_active_user()` additionally checks `is_active`. The `DEV_USER` constant is kept only for test fixtures. Do not revert to the stub.
- **Authz response convention**:
  - **403 FORBIDDEN** — endpoint-level denial: the user is authenticated but not allowed to use this endpoint at all (e.g. doctor hitting `/v1/admin/*`, deactivated account). The endpoint exists; the user just can't use it. There's no resource-existence to leak.
  - **404 NOT_FOUND** — resource-level denial: the user requested a specific resource owned by someone else (e.g. doctor B requesting doctor A's case, run, or upload). Return 404 — identical to "doesn't exist" — so the API does not leak which IDs are real. Cross-user access attempts must be logged at WARNING with `user_id`, `resource_id`, and owner id for forensics. Single point of enforcement: `case_service.get_or_404` (uploads and runs reach it via the run → upload → case chain).

## Core Data Flow
- **Upload flow**: Frontend requests presigned POST URL → uploads directly to S3 → confirms to backend → backend creates `InferenceRun` → dispatches to AI service (Modal.com)
- **AI Callback**: AI service POSTs results to `POST /v1/internal/inference/callback` → backend updates `InferenceRun` status and stores bounding-box results
- **Polling**: Frontend polls `GET /v1/uploads/{id}/infer/latest` for results

## Database Tables
Six tables in total: `users`, `refresh_tokens`, `cases`, `uploads`, `inference_runs`, `audit_logs`.
Always check existing models before creating a migration to avoid duplicates.

## Testing Patterns
- Tests use a separate `spinexr_test` database.
- Every test rolls back inside a savepoint — safe to run against a shared local server.
- S3 and AI dispatch are **mocked** in `tests/conftest.py` — no real AWS or Modal credentials needed for tests.
- To run tests outside Docker, ensure the `db` container is running (`make dev`) and set:
  ```
  DATABASE_URL=postgresql+asyncpg://spinexr:spinexr@localhost:5432/spinexr_test
  ```

## Common Workflows
- **Adding an Endpoint**:
  1. Add Pydantic schemas in `app/schemas/`.
  2. Draft the service function in `app/services/` (keep imports even if not used yet).
  3. Create the route in `app/api/v1/`.
- **Updating Models**:
  1. Modify `app/models/`.
  2. Run `make migrate-new` and `make migrate`.
- **Auth endpoints** (`app/api/v1/auth.py`):
  - `POST /v1/auth/login` — bcrypt verify, returns access + refresh token
  - `POST /v1/auth/refresh` — opaque refresh token rotation (SHA-256 hash in DB)
  - `POST /v1/auth/logout` — revokes refresh token
  - `GET /v1/auth/me` — returns current user profile
  - `POST /v1/auth/password-reset/request` — always returns 200; sends reset email if user exists (prevents enumeration); rate-limited 5/hour
  - `POST /v1/auth/password-reset/confirm` — validates JWT (purpose=password_reset, exp 30m), updates password, revokes all refresh tokens of that user; rate-limited 5/hour

## Remember: Do not make any changes until you have 95% confidence in what you need to build. Ask me follow-up questions until you reach that confidence.

## Maintaining This Guide
- Update CLAUDE.md when architectural patterns, rules, or workflows change
- Keep it in sync with the actual codebase structure and conventions
- This is a living document for the team — it should evolve as the project evolves.