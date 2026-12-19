.DEFAULT_GOAL := help
COMPOSE      ?= docker compose
PROD_COMPOSE ?= docker compose -f docker-compose.prod.yml

.PHONY: help env up migrate demo down test lint eval smoke-prod clean

help: ## Show this help
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-12s %s\n", $$1, $$2}'

env: ## Create .env from .env.example if missing
	@test -f .env || (cp .env.example .env && echo "Created .env from .env.example")

up: env ## Build and start the development stack (waits until healthy)
	$(COMPOSE) up -d --build --wait db
	$(COMPOSE) run --rm backend alembic upgrade head
	$(COMPOSE) up -d --build --wait
	@echo "Dashboard: http://localhost:5173   API docs: http://localhost:8000/docs"

migrate: ## Apply database migrations
	$(COMPOSE) run --rm backend alembic upgrade head

demo: up ## One command: start everything, simulate an incident, investigate it, approve and validate a fix
	python3 scripts/demo.py --expect-action increase_db_pool_size --approve "Demo Operator" --validate

down: ## Stop the development stack (keeps the database volume)
	$(COMPOSE) down

test: ## Run backend, simulator and frontend tests in containers
	$(COMPOSE) run --rm backend pytest tests simulator/tests -q
	$(COMPOSE) run --rm frontend npm test

lint: ## Lint and type-check (needs: pip install -r backend/requirements-dev.txt)
	ruff check .
	mypy

eval: ## Run the root-cause benchmark (10 seeds per scenario)
	$(COMPOSE) run --rm backend python scripts/evaluate.py

smoke-prod: ## Build the production images and run the runtime smoke test
	./scripts/smoke_prod.sh

clean: ## Stop everything and delete the database volume
	$(COMPOSE) down -v
