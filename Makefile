PY := .venv/bin
OPENAPI_TS := openapi-typescript@7.13.0

.PHONY: zip-ext local-up local-api local-auth dev test eval migrate gen-types lint check build-ext build-web e2e-web test-db e2e e2e-live verify

dev:
	$(PY)/uvicorn app.main:app --reload

test:
	$(PY)/pytest
	npm test --workspace extension --workspace web

# Integration + RAGAS suites call real APIs and cost money.
eval:
	$(PY)/pytest -m integration

# Full stack with no cloud accounts: compose Postgres/Redis + a dev-only auth server.
LOCAL_ENV := DATABASE_URL=postgresql://postgres:postgres@localhost:54329/autoagent \
	SUPABASE_URL=http://localhost:54330 REDIS_URL=redis://localhost:63799/0

local-up:
	docker compose up -d --wait
	$(LOCAL_ENV) $(PY)/alembic upgrade head

local-auth:
	$(PY)/python scripts/dev_auth.py

local-api:
	$(LOCAL_ENV) $(PY)/uvicorn app.main:app --reload

migrate:
	$(PY)/alembic upgrade head

# Pydantic -> OpenAPI -> TS types (CLAUDE.md rule 3). No running server needed.
gen-types:
	PYTHONPATH=. $(PY)/python scripts/dump_openapi.py
	npx --yes $(OPENAPI_TS) openapi.json -o packages/api-types/api.ts

lint:
	$(PY)/ruff check .
	$(PY)/ruff format --check .
	npm run lint --workspace extension --workspace web
	npm run typecheck --workspace extension --workspace web

check: lint test gen-types
	git diff --exit-code packages/api-types/api.ts

# Loadable unpacked extension in extension/dist (set VITE_* in extension/.env first).
build-ext:
	cd extension && npm run build

build-web:
	npm run build --workspace web

# Chrome Web Store upload: needs VITE_API_ORIGIN, VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY (env or extension/.env).
zip-ext: build-ext
	cd extension/dist && zip -qr ../autoagent-extension.zip . && echo "extension/autoagent-extension.zip"

# Real extension in real Chromium against fixtures + a local API stub. Free, ~15s. Not in `check`.
e2e:
	cd extension && npm run e2e

# Web app + real API + real Postgres (make local-up first); Auth and OpenAI are stand-ins.
e2e-web:
	cd web && npm run e2e

# Every repository query against a real Postgres. Free.
test-db:
	$(LOCAL_ENV) $(PY)/pytest -m integration tests/test_repositories_sql.py tests/test_copilot_repos.py tests/test_reliability_repo.py tests/test_market_comps_repo.py

# Real extension against the real local API (`make dev`) and live sites. Spends a few cents of OpenAI.
e2e-live:
	cd extension && npm run e2e:live

# Run before saying "done": unit tests, lint, types, real SQL, then both UIs in a real browser.
# `make e2e-live` additionally needs a live Supabase project and spends a few cents.
verify: check test-db e2e e2e-web
