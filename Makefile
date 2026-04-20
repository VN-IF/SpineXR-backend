.PHONY: dev dev-seed stop logs shell migrate migrate-rollback migrate-history migrate-new \
        lint format test test-cov setup setup-seed create-test-db

# ── Docker Compose helpers ────────────────────────────────────────────────────

## Start the stack in the background (hot-reload enabled).
dev:
	docker compose up -d --build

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
