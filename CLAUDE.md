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

## Code Quality & Conventions (post-skeleton)
The project is **complete** — the skeleton phase is over. The old "no linting /
preserve placeholder imports" rules no longer apply.
- **Linting/formatting is ON**: `ruff` is the linter & formatter. Use `make lint`
  (check) and `make format` (auto-fix). CI runs `ruff check app tests` as a
  **blocking gate** (see `.github/workflows/ci.yml`), so keep the tree lint-clean.
- **No dead code**: remove unused imports/variables — they are no longer
  placeholders. Ruff rule `F` enforces this.
- **Line length**: 120 (configured in `pyproject.toml`).
- **Scope your edits**: change the logic requested; avoid drive-by rewrites of
  unrelated code. Comments, docstrings, and structure stay in English.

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
This describes the **persistent** (non-trial) flow — see "Trial (Phase 1)" below for the
ephemeral doctor-trial flow, which never creates a Case/Upload/InferenceRun row.
- **Upload flow**: Frontend requests presigned POST URL → uploads directly to S3 → confirms to backend → backend creates `InferenceRun` → dispatches to AI service (Modal.com)
- **AI Callback**: AI service POSTs results to `POST /v1/internal/inference/callback` → backend updates `InferenceRun` status and stores bounding-box results
- **Polling**: Frontend polls `GET /v1/uploads/{id}/infer/latest` for results

## Database Tables
Seven tables: `users`, `refresh_tokens`, `cases`, `uploads`, `inference_runs`, `audit_logs`,
`trial_feedback`. Always check existing models before creating a migration to avoid duplicates.
- `trial_feedback` is the **only** table the Trial (Phase 1) flow writes to — see below. It has
  no `user_id`/`patient_id`/`case_id`/`upload_id`/`run_id` column by design; a row can never be
  traced back to who submitted it.

## Trial (Phase 1)
Ephemeral orchestrator for a doctor-facing trial — see `PHASE1_BACKEND.md` for the full product
spec (data flow, agent contract, non-negotiable constraints). Summary for future edits:
- Endpoints (`app/api/v1/trial.py`, all JWT-protected + rate-limited):
  `POST /v1/trial/infer` (ephemeral inference), `POST /v1/trial/chat` (SSE proxy to the LLM
  agent), `POST /v1/trial/report` (draft report via the agent), `POST /v1/trial/feedback`
  (anonymous, the only persisted write).
- **No persistence** for infer/chat/report — no Case/Upload/InferenceRun row is ever created.
  `/v1/trial/infer` puts the image to S3 under a `trial/` key **temporarily** (deviates from the
  literal "ảnh không tới S3" wording in the ticket doc — a 2026-07-01 product decision accepted
  this so the flow could reuse the existing `dispatch_inference()`/Modal contract, which only
  accepts an `s3_key`); the object is deleted in a `finally` block regardless of outcome.
- `app/core/trial_registry.py` — in-memory `run_id -> result` correlation (single-process only;
  would need a shared store like Redis if Trial is ever scaled to multiple instances). The AI
  callback lands on `POST /v1/internal/trial/runs/{run_id}/complete|fail` (`app/api/v1/internal.py`,
  same callback-token auth as the persistent flow) and resolves it instead of writing to
  `inference_runs`.
- `app/core/deid_detector.py` (BE-P1-01) is a **supervisory metadata check** only —
  de-identification itself is the frontend's job (the doctor manually redacts visible patient
  text before upload). The detector only inspects image **metadata** (EXIF tags / PNG text
  chunks) — the one channel manual pixel-redaction can't cover. A "flagged" image is discarded
  before it ever touches S3 or the AI service, and logs a `deid.incident` audit entry (category
  only, never PII content). Automatic burned-in-text OCR was **removed** on 2026-07-02 (both
  frontend and backend dropped auto-OCR de-id); there is no Tesseract/`pytesseract` dependency.
- `app/core/redaction.py` (BE-P1-02) redacts free text before it leaves the backend — chat
  messages before they reach the agent, feedback comments before they're stored. Also used
  by `deid_detector` to scan image metadata for the same PII patterns.
- `app/core/agent_client.py` (BE-P1-05) talks to the separate LLM agent service
  (`AGENT_SERVICE_URL`, default `:8001` — same default port as `scripts/fake_ai.py`; run them on
  different ports locally). Chat streaming never retries (would duplicate already-sent tokens);
  report generation retries transient failures with manual backoff, matching `core/inference.py`'s
  existing pattern (not `tenacity` — not a project dependency).
- Any module calling `dispatch_inference`/`agent_client.*` must import the **module**
  (`from app.core import inference as inference_core`) and call it as `inference_core.dispatch_inference(...)`,
  not `from app.core.inference import dispatch_inference`. The latter binds a local copy at
  import time that `tests/conftest.py`'s `mock_dispatch` autouse fixture cannot intercept — a real
  network call to the live Modal/agent endpoint will fire during tests otherwise.
  `app/services/inference_service.py` used the unsafe form too (pre-existing, unrelated to Trial)
  and was fixed the same way once discovered.

## Testing Patterns
- Tests use a separate `spinexr_test` database.
- Every test rolls back inside a savepoint — safe to run against a shared local server.
- S3 and AI dispatch are **mocked** in `tests/conftest.py` — no real AWS or Modal credentials needed for tests.
- To run tests outside Docker, ensure the `db` container is running (`make dev`) and set:
  ```
  DATABASE_URL=postgresql+asyncpg://spinexr:spinexr@localhost:5432/spinexr
  ```
  (`tests/conftest.py` derives `.../spinexr_test` from this automatically — pass the base URL,
  not the `_test` one.)
- `tests/conftest.py`'s `test_engine` uses `NullPool`. pytest-asyncio gives each test function
  its own event loop; a pooled asyncpg connection is bound to whichever loop was running when it
  was first checked out, so reusing one across tests raises `InterfaceError: cannot perform
  operation: another operation is in progress` / `attached to a different loop` the moment a
  route test actually writes to the DB. `NullPool` opens a fresh connection per checkout instead.
  This was undiscovered until BE-P1-04 added the first route-level test that writes to the DB —
  every prior test either avoided the DB entirely or never exercised `client`/`admin_client` for
  a write.
- `client`/`admin_client` fixtures **merge** their `User` fixture into the DB (still rolled back
  at teardown). Needed because `audit_logs.user_id` has a FK to `users` — any route that calls
  `app.core.audit.log(db, ..., user_id=user.id)` (most of them) raises `IntegrityError` deep
  inside `audit.log()`'s own try/except otherwise, poisoning the transaction for the rest of the
  test even though the error itself is swallowed.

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

## Deployment (staging & production)
- **Dev vs prod compose are separate files.** `docker-compose.yml` is dev-only
  (source bind-mount + `uvicorn --reload`). `docker-compose.prod.yml` runs the
  immutable image pulled from GHCR (no mount, no reload), behind Caddy (auto-TLS).
  Never run staging/prod from the dev compose file.
- **Build once, promote the same image.** CI builds & pushes a SHA-tagged image;
  the tag validated on staging is the one promoted to production. Code never runs
  directly on a server.
- **Pipeline** (`.github/workflows/`): `ci.yml` runs pytest on PRs/pushes (and is
  reusable via `workflow_call`); `deploy.yml` builds → pushes to GHCR → deploys
  over SSH. Push to `main` → staging; push tag `v*` → production (gated by the
  `production` GitHub Environment's required reviewers).
- **CI runs ruff** (`ruff check app tests`) as a blocking gate alongside pytest.
- **Secrets** live in a `.env` on each server (chmod 600), never committed.
  Templates: `deploy/env.{staging,production}.example`. DB creds, JWT, AWS, Modal
  tokens, SMTP all come from there; `DATABASE_URL` is injected by the prod compose.
- **DB backups**: `deploy/backup_db.sh` (pg_dump → gzip → rotate → optional S3),
  scheduled via host cron. Restore/rollback steps in `deploy/README.md`.
- **Manual server ops**: `make prod-pull|prod-migrate|prod-up|prod-down|prod-logs|prod-deploy`.
- Full runbook (server bootstrap, DNS, GitHub Environments, restore, rollback):
  `deploy/README.md`.

## Remember: Do not make any changes until you have 95% confidence in what you need to build. Ask me follow-up questions until you reach that confidence.

## Maintaining This Guide
- Update CLAUDE.md when architectural patterns, rules, or workflows change
- Keep it in sync with the actual codebase structure and conventions
- This is a living document for the team — it should evolve as the project evolves.