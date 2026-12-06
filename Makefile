# VERTICE developer commands. Run `make` to list them.
.DEFAULT_GOAL := help
.PHONY: help install migrate dev worker frontend frontend-dev test check telegram-test data replay preview plan recheck close nightly weekly gate backup lint format
.PHONY: up down status logs update ai-login ai-status server-check server-data server-backup server-gate

BACKEND := backend
UV_RUN := cd $(BACKEND) && uv run --frozen

help: ## List the available commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-14s %s\n", $$1, $$2}'

install: ## Install the pinned backend and dashboard dependencies
	cd $(BACKEND) && uv sync --frozen
	cd frontend && npm ci --no-audit --no-fund

migrate: ## Create or upgrade the database schema
	$(UV_RUN) alembic upgrade head

dev: migrate ## Run the API locally with auto-reload on http://127.0.0.1:8000
	$(UV_RUN) uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

frontend: ## Build the dashboard; make dev then serves it on http://127.0.0.1:8000
	cd frontend && npm run build

frontend-dev: ## Dashboard with live reload on http://127.0.0.1:5173 (needs make dev running)
	cd frontend && npm run dev

worker: migrate ## Run the scheduler and the watcher (daily tasks, live prices, Telegram)
	$(UV_RUN) python -m scheduler

test: ## Run the whole test suite (backend and dashboard)
	$(UV_RUN) pytest
	cd frontend && npm test --silent

check: ## Test every data source with a real request and show its status
	$(UV_RUN) python -m collectors.check

telegram-test: ## Send one test message to your Telegram chat
	$(UV_RUN) python -m notify.check

data: migrate ## Download universe, two years of daily bars and macro data (takes minutes)
	$(UV_RUN) python -m engine.ingest all

replay: migrate ## Replay past days: make replay FROM=2026-05-01 TO=2026-10-30 [AI=simulated]
	$(UV_RUN) python -m replay --from $(FROM) --to $(TO) --ai $(or $(AI),none)

preview: migrate ## Show the plan from the downloaded data: make preview [AI=simulated|real]
	$(UV_RUN) python -m engine.preview --ai $(or $(AI),none)

plan: migrate ## Build and save today's plan: make plan [AI=real|simulated|none]
	$(UV_RUN) python -m engine.daily premarket --ai $(or $(AI),real)

recheck: migrate ## Review today's plan after the open (purchases that opened too high)
	$(UV_RUN) python -m engine.daily recheck

close: migrate ## Settle the day: shadows, exit rules on them and the day's capital
	$(UV_RUN) python -m engine.daily close

nightly: migrate ## Nightly review: outcomes, calibration and lessons: make nightly [AI=real|simulated|none]
	$(UV_RUN) python -m learning.nightly nightly --ai $(or $(AI),real)

weekly: migrate ## Weekly summary against SPY (the calibration is trained again)
	$(UV_RUN) python -m learning.nightly weekly

gate: migrate ## Gate to real money: the paper period's checklist and the honest report vs SPY
	$(UV_RUN) python -m learning.gate

backup: migrate ## Back up the database now (the newest 14 are kept, in data/backups)
	$(UV_RUN) python -m ops.backup now

lint: ## Check code style and common mistakes (and the dashboard's types)
	$(UV_RUN) ruff check .
	$(UV_RUN) ruff format --check .
	cd frontend && npm run typecheck --silent

format: ## Rewrite the code in the project's style
	$(UV_RUN) ruff format .
	$(UV_RUN) ruff check --fix .

# --- on the server (VPS): everything runs in Docker -------------------------------------------

up: ## Server: build and start Caddy (HTTPS), the API and the worker
	docker compose up -d --build

down: ## Server: stop everything (the database and the logins stay in their volumes)
	docker compose down

status: ## Server: state of each service and of the worker's heartbeat
	docker compose ps
	@curl -fsS http://127.0.0.1:8000/api/health || echo "La API no responde en este servidor."

logs: ## Server: follow the logs of every service (Ctrl+C to leave)
	docker compose logs -f --tail=200

update: ## Server: bring the latest version and restart it
	git pull --ff-only
	docker compose up -d --build

ai-login: ## Server: log in to Claude Code once (the AI analyst uses your subscription)
	@echo "Abre el enlace que aparece, inicia sesión con tu cuenta de Claude y pega aquí el código."
	docker compose exec worker claude auth login --claudeai

ai-status: ## Server: whether Claude Code has a session
	docker compose exec -T worker claude auth status --text

server-check: ## Server: test every data source and send a test message to Telegram
	docker compose exec -T worker python -m collectors.check
	docker compose exec -T worker python -m notify.check

server-data: ## Server: download the universe, two years of daily bars and macro data
	docker compose exec -T worker python -m engine.ingest all

server-backup: ## Server: back up the database now (also runs by itself every day at 17:30 NY)
	docker compose exec -T worker python -m ops.backup now

server-gate: ## Server: gate to real money, same as the panel in Rendimiento
	docker compose exec -T worker python -m learning.gate
