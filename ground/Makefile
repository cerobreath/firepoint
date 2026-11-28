COMPOSE := docker compose -f compose.yaml -f compose.dev.yaml

.PHONY: env dev up web seed logs ps down reset verify

env:
	@sh dev/make_env.sh

dev: env
	$(COMPOSE) up -d --build
	@echo "web (HMR)  http://localhost:5173"
	@echo "built app  http://localhost:8080"
	@echo "grafana    http://localhost:3000"

up: env
	docker compose up -d --build

web:
	cd web && npm ci --no-audit --no-fund && FP_API_PROXY=http://localhost:8080 npx vite

seed:
	$(COMPOSE) run --rm -T --no-deps -v "$(CURDIR)/dev:/seed:ro" --entrypoint python worker /seed/seed_demo.py

logs:
	$(COMPOSE) logs -f --tail=100 api worker web

ps:
	$(COMPOSE) ps

down:
	$(COMPOSE) down

reset:
	$(COMPOSE) down -v

verify:
	cd web && npm run verify
