.PHONY: dev dev-local dev-seed stop logs shell migrate \
        migrate-rollback migrate-history migrate-new lint format test test-cov \
        setup setup-seed create-test-db \
        prod-pull prod-migrate prod-up prod-down prod-logs prod-deploy

# ── Env file selector ─────────────────────────────────────────────────────────
# Override with: make dev ENV_FILE=.env.staging
# Or use the dev-{local,staging,prod} shortcuts below.
ENV_FILE ?= .env
export ENV_FILE

# ── Docker Compose helpers ────────────────────────────────────────────────────

## Start the stack in the background (hot-reload enabled).
dev:
	docker compose up -d --build

## Run the dev stack against a non-default env file (still hot-reload).
dev-local:
	$(MAKE) dev ENV_FILE=.env.local

# NOTE: staging/production are NOT run from this dev compose file. They use the
# immutable image via docker-compose.prod.yml — see the "Production" section
# below and deploy/README.md.

## Start the stack and seed sample users & cases on startup.
dev-seed:
	SEED_DATA=true docker compose up -d --build

## Stop all containers (keep volumes).
stop:
	docker compose down

## Tail logs from all services (Ctrl-C to exit).
logs:
	docker compose logs -f

## Open an interactive shell inside the running backend container.
shell:
	docker compose exec backend bash

# ── Alembic migrations ────────────────────────────────────────────────────────

## Create the test database (idempotent – safe to run multiple times).
create-test-db:
	docker compose exec db psql -U spinexr -c "CREATE DATABASE spinexr_test;" || true

## Apply all pending migrations.
migrate:
	docker compose exec backend alembic upgrade head

## Roll back the most recent migration.
migrate-rollback:
	docker compose exec backend alembic downgrade -1

## Show applied migration history.
migrate-history:
	docker compose exec backend alembic history --verbose

## Generate a new migration file.
## Usage: make migrate-new MSG="add index on uploads.status"
migrate-new:
	@test -n "$(MSG)" || (echo "Usage: make migrate-new MSG=\"your message\"" && exit 1)
	docker compose exec backend alembic revision --autogenerate -m "$(MSG)"

# ── Code quality ──────────────────────────────────────────────────────────────

## Run ruff linter (no auto-fix).
lint:
	docker compose exec backend ruff check app tests

## Auto-format with ruff.
format:
	docker compose exec backend ruff format app tests
	docker compose exec backend ruff check --fix app tests

# ── Tests ─────────────────────────────────────────────────────────────────────

## Run the full test suite.
test:
	docker compose exec backend pytest -v

## Run tests with HTML coverage report (opens at htmlcov/index.html).
test-cov:
	docker compose exec backend pytest --cov=app --cov-report=html --cov-report=term-missing -v

# ── First-time setup ──────────────────────────────────────────────────────────

## Bootstrap a fresh dev environment.
setup:
	@cp -n .env.example .env || true
	@echo "✅  Copied .env.example → .env  (edit it now if needed)"
	$(MAKE) dev
	@echo "⏳  Waiting for DB to be ready…"
	@sleep 5
	$(MAKE) migrate
	$(MAKE) create-test-db
	@echo ""
	@echo "🚀  SpineXR backend is running at http://localhost:8000"
	@echo "📬  MailHog web UI at            http://localhost:8025"
	@echo "📖  API docs at                  http://localhost:8000/docs"

## Bootstrap a fresh dev environment with sample data.
setup-seed:
	@cp -n .env.example .env || true
	@echo "✅  Copied .env.example → .env  (edit it now if needed)"
	$(MAKE) dev
	@echo "⏳  Waiting for DB to be ready…"
	@sleep 5
	$(MAKE) migrate
	$(MAKE) create-test-db
	@echo "🌱  Restarting backend with SEED_DATA=true…"
	SEED_DATA=true docker compose up -d
	@echo ""
	@echo "🚀  SpineXR backend is running at http://localhost:8000 (with sample data)"
	@echo "📬  MailHog web UI at            http://localhost:8025"
	@echo "📖  API docs at                  http://localhost:8000/docs"

# ── Production / staging (docker-compose.prod.yml) ─────────────────────────────
# These operate the IMMUTABLE prod stack and are meant to run ON THE SERVER from
# the deploy directory (which holds docker-compose.prod.yml + .env, shared with
# the agent and frontend services — see docs/superpowers/specs/2026-07-26-vps-
# deployment-design.md). CI normally drives deploys; these targets exist for
# manual ops & emergencies, and are scoped to the `backend` service only —
# agent/frontend are owned by their own repos.
# BACKEND_IMAGE / BACKEND_IMAGE_TAG are read from the server's .env (override
# BACKEND_IMAGE_TAG in the shell to pin a specific image, e.g.
# `BACKEND_IMAGE_TAG=sha-abc1234 make prod-up`).

PROD_COMPOSE = docker compose -f docker-compose.prod.yml

## Pull the backend image referenced by BACKEND_IMAGE:BACKEND_IMAGE_TAG.
prod-pull:
	$(PROD_COMPOSE) pull backend

## Apply DB migrations using the prod image.
prod-migrate:
	$(PROD_COMPOSE) run --rm backend alembic upgrade head

## Start (or update) the backend service in the background.
prod-up:
	$(PROD_COMPOSE) up -d backend

## Stop the backend service (keeps db/agent/frontend and volumes/data).
prod-down:
	$(PROD_COMPOSE) stop backend

## Tail backend logs.
prod-logs:
	$(PROD_COMPOSE) logs -f backend

## Full manual deploy: pull → migrate → up.
prod-deploy: prod-pull prod-migrate prod-up
