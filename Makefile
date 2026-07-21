PYTHON    := /opt/homebrew/bin/python3.11
UVICORN   := $(PYTHON) -m uvicorn
PG_BIN    := /opt/homebrew/opt/postgresql@16/bin
PGDATA    := /opt/homebrew/var/postgresql@16

.PHONY: db-up db-down migrate run-api run-orchestrator run-worker frontend setup-db

# Start Postgres (Homebrew) and create DB/user if needed
db-up:
	@$(PG_BIN)/pg_ctl -D $(PGDATA) status > /dev/null 2>&1 || $(PG_BIN)/pg_ctl -D $(PGDATA) start -l $(PGDATA)/server.log
	@sleep 1
	@$(PG_BIN)/psql -U $(USER) postgres -tc "SELECT 1 FROM pg_roles WHERE rolname='perpetua'" | grep -q 1 || \
		$(PG_BIN)/psql -U $(USER) postgres -c "CREATE USER perpetua WITH PASSWORD 'perpetua';"
	@$(PG_BIN)/psql -U $(USER) postgres -tc "SELECT 1 FROM pg_database WHERE datname='perpetua'" | grep -q 1 || \
		$(PG_BIN)/psql -U $(USER) postgres -c "CREATE DATABASE perpetua OWNER perpetua;"
	@echo "Postgres is up. Database 'perpetua' ready."

db-down:
	$(PG_BIN)/pg_ctl -D $(PGDATA) stop

# Also supports docker compose if Docker is available
db-up-docker:
	docker compose up -d db
	@until docker compose exec db pg_isready -U perpetua > /dev/null 2>&1; do sleep 1; done

db-down-docker:
	docker compose down

migrate:
	$(PYTHON) -m alembic -c db/alembic.ini upgrade head

run-api:
	$(UVICORN) perpetua.api.main:app --reload --port 8000

run-orchestrator:
	$(PYTHON) -m perpetua.orchestrator.main

run-worker:
	$(PYTHON) -m perpetua.worker.main

frontend:
	cd frontend && npm run dev
