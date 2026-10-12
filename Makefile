# TS steps (eslint, tsc, vitest) join lint/test in Phase 4, once extension/ exists.
PY := .venv/bin
OPENAPI_TS := openapi-typescript@7.13.0

.PHONY: dev test eval migrate gen-types lint check

dev:
	$(PY)/uvicorn app.main:app --reload

test:
	$(PY)/pytest

# Integration + RAGAS suites call real APIs and cost money.
eval:
	$(PY)/pytest -m integration

migrate:
	$(PY)/alembic upgrade head

# Pydantic -> OpenAPI -> TS types (CLAUDE.md rule 3). No running server needed.
gen-types:
	PYTHONPATH=. $(PY)/python scripts/dump_openapi.py
	npx --yes $(OPENAPI_TS) openapi.json -o packages/api-types/api.ts

lint:
	$(PY)/ruff check .
	$(PY)/ruff format --check .

check: lint test gen-types
	git diff --exit-code packages/api-types/api.ts
