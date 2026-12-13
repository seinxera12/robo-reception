.PHONY: up down reset seed logs smoke agent-sync agent-anchor agent-verify agent-snapshot agent-lint

PYTHON ?= uv run --no-sync python

up:
	docker compose up -d --build

down:
	docker compose down

reset:
	docker compose down -v
	docker compose up -d --build

seed:
	docker compose exec reception-api python seed.py

logs:
	docker compose logs -f reception

smoke:
	pytest tests/integration/ -x -q

agent-snapshot:
	$(PYTHON) .agents/scripts/repo_snapshot.py

agent-sync:
	$(PYTHON) .agents/scripts/sync_check.py

agent-anchor:
	$(PYTHON) .agents/scripts/sync_check.py --anchor

agent-verify:
	$(PYTHON) .agents/scripts/verify_gate.py

agent-lint:
	$(PYTHON) .agents/scripts/harness_lint.py
