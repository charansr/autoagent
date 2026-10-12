PY := .venv/bin
OPENAPI_TS := openapi-typescript@7.13.0

.PHONY: dev test eval migrate gen-types lint check build-ext

dev:
	$(PY)/uvicorn app.main:app --reload

test:
	$(PY)/pytest
	cd extension && npm test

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
	cd extension && npm run lint && npm run typecheck

check: lint test gen-types
	git diff --exit-code packages/api-types/api.ts

# Loadable unpacked extension in extension/dist (set VITE_* in extension/.env first).
build-ext:
	cd extension && npm run build
