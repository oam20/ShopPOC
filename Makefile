COMPOSE = docker-compose --env-file .env.local -f infra/docker-compose.yml

.PHONY: up down ps logs migrate seed db-shell test lint web-check

up:
	$(COMPOSE) up -d --build

down:
	$(COMPOSE) down

ps:
	$(COMPOSE) ps

logs:
	$(COMPOSE) logs -f

migrate:
	$(COMPOSE) run --rm migrate

seed:
	$(COMPOSE) run --rm api python -m app.scripts.seed

db-shell:
	docker exec -it shop-postgres psql -U shop -d shop

test:
	$(COMPOSE) run --rm api-dev pytest -q

lint:
	$(COMPOSE) run --rm api-dev sh -c "ruff check . && mypy app && lint-imports"

web-check:
	$(COMPOSE) exec -T web sh -c "npm run lint && npm run typecheck"
