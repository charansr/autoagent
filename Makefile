PY := .venv/bin
OPENAPI_TS := openapi-typescript@7.13.0

.PHONY: dev test eval migrate gen-types lint check build-ext e2e e2e-live verify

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

# Real extension in real Chromium against fixtures + a local API stub. Free, ~15s. Not in `check`.
e2e:
	cd extension && npm run e2e

# Real extension against the real local API (`make dev`) and live sites. Spends a few cents of OpenAI.
e2e-live:
	cd extension && npm run e2e:live

# Run before saying "done" on anything that touches the API or the extension: unit tests,
# lint, types, then the real extension in a real browser (hermetic, then live on a fresh listing).
verify: check e2e e2e-live
