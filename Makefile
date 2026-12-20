# Developer entrypoints. Everything here is safe to run repeatedly.
SHELL := /bin/bash
BACKEND := backend
VENV := $(BACKEND)/.venv
PY := $(VENV)/bin/python
PIP := $(VENV)/bin/pip

.PHONY: help setup install api web test test-unit lint format typecheck migrate revision \
        compose-up compose-down compose-logs clean

help:                       ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

setup: install              ## Install backend and frontend dependencies

install:                    ## Create the virtualenv and install everything
	python3 -m venv $(VENV)
	$(PIP) install -q -e '$(BACKEND)[dev]'
	cd frontend && npm install

api:                        ## Run the API with reload
	$(PY) -m uvicorn app.main:app --app-dir $(BACKEND) --reload --port 8000

web:                        ## Run the frontend dev server
	cd frontend && npm run dev

test:                       ## Run the backend test suite
	$(PY) -m pytest $(BACKEND) -q

test-unit:                  ## Run unit tests only (no external services)
	$(PY) -m pytest $(BACKEND) -q -m unit

test-db:                    ## Run the full suite against a throwaway PostgreSQL
	$(PY) $(BACKEND)/scripts/local_pg.py --print-dsn --no-wait >/dev/null
	@echo "Start PostgreSQL with: $(PY) $(BACKEND)/scripts/local_pg.py   (then re-run with AEGIS_TEST_DB_URL set)"

lint:                       ## Lint backend and type-check frontend
	$(VENV)/bin/ruff check $(BACKEND)
	cd frontend && npx tsc -b --noEmit

format:                     ## Format the backend
	$(VENV)/bin/ruff format $(BACKEND)

typecheck:                  ## mypy over the backend
	$(VENV)/bin/mypy $(BACKEND)/app

migrate:                    ## Apply migrations
	cd $(BACKEND) && ../$(VENV)/bin/alembic upgrade head

revision:                   ## Create a migration: make revision m="add users"
	cd $(BACKEND) && ../$(VENV)/bin/alembic revision --autogenerate -m "$(m)"

compose-up:                 ## Start the full stack
	docker compose up --build -d

compose-down:               ## Stop the full stack
	docker compose down

compose-logs:               ## Follow logs
	docker compose logs -f --tail=100

clean:                      ## Remove caches and build output
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf frontend/dist frontend/.vite .pytest_cache
