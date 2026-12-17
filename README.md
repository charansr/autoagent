# AutoAgent

AutoAgent is a used-car research assistant. A Chrome extension and a web app show a Deal Score, a Risk Score and a True Monthly Cost, plus a streaming AI copilot, on Craigslist and Cars.com listings, and a proactive search emails you when a matching car shows up.

The main design rule: **scores are deterministic Python functions. The LLM never outputs a score.** It extracts structured facts from listing text, writes explanations, and chats. Any number you see comes from code in `scoring/` that you can unit test.

## Screenshots

![Landing page](assets/screenshots/landing.png)
![Saved-listings dashboard](assets/screenshots/dashboard.png)
![Listing detail with scorecard and copilot](assets/screenshots/listing.png)
![Dashboard with a proactive-search alert](assets/screenshots/dashboard-alert.png)
![Saved searches](assets/screenshots/searches.png)

## Architecture

```mermaid
flowchart LR
  EXT[Chrome extension<br/>MV3 + React] -->|via service worker| API
  WEB[Web app<br/>React + Vite] -->|fetch / SSE over POST| API
  API[FastAPI] --> PG[(Postgres + pgvector<br/>Supabase)]
  API --> REDIS[(Redis<br/>broker, counters)]
  API --> OAI[OpenAI]
  API -.traces.-> LS[LangSmith]
  API --> NHTSA[NHTSA, EIA,<br/>fueleconomy.gov]
  BEAT[Celery beat<br/>every 2h] --> REDIS
  REDIS --> WORKER[Celery worker<br/>queues scrape, score, notify]
  WORKER --> APIFY[Apify<br/>Craigslist and Cars.com actors]
  WORKER --> PG
  WORKER --> OAI
  WORKER --> SMTP[SMTP<br/>alert email]
```

Everything in the diagram is built and covered by tests. Live Apify, live SMTP and a hosted Supabase project have not been exercised; local runs use Postgres in Docker and stand-in servers (see "Run it locally").

## Stack

| Layer | Tech |
| --- | --- |
| API | Python 3.13, FastAPI, asyncpg (no ORM), Pydantic v2, slowapi |
| Data | Postgres 16 with pgvector (HNSW index), Alembic migrations |
| Auth | Supabase Auth JWTs, validated against the JWKS (ES256) |
| LLM | OpenAI SDK behind one gateway (`LLMService`), `text-embedding-3-small`, LangSmith tracing |
| RAG / agent | LangChain retriever wrapper, LangGraph copilot agent |
| Background | Celery + Beat + Flower, Redis, Apify, SMTP |
| Extension | Chrome MV3, TypeScript (strict), React, Vite |
| Web app | React 18, Vite, Tailwind, Zustand |
| Shared UI | `packages/shared` (npm workspace): API client, SSE parser, scorecard components |
| Tests | pytest, RAGAS, Vitest + React Testing Library, Playwright |

## How a request flows

### Opening a listing: scorecard

1. A content script in `extension/src/content/` reads the page with the per-site scrapers in `extension/src/scrapers/` (selector config plus pure text parsers).
2. The sidebar UI calls the shared client (`packages/shared/src/client.ts`). In the extension the transport sends the call to the service worker (`extension/src/background/service_worker.ts`), which attaches the auth token and calls `POST /api/v1/analyze`.
3. `app/routes/analyze.py` applies the per-IP rate limit and a 24 hour cache keyed on the listing URL, then hands off to `app/services/analysis.py`.
4. The analyzer runs enrichment concurrently: LLM feature extraction from the description (`app/services/llm.py`), NHTSA recalls and complaints, market comps and RAG retrieval from Postgres, gas price and MPG.
5. The pure functions in `scoring/` (`deal_score.py`, `risk_score.py`, `cost.py`) turn those inputs into the three numbers. Missing inputs are labelled "estimated" or "insufficient data" and risk weights are redistributed, rather than failing the request.
6. The result is stored (`scores`, `listings`) through the repository classes in `app/repositories/` and returned. `POST /api/v1/listings/{id}/explain` adds an LLM-written explanation of the scores, cached in `scores.explain_json`.

### Copilot: SSE over POST

The browser's `EventSource` only does GET, so `POST /api/v1/chat` (`app/routes/chat.py`) returns a `StreamingResponse` of server-sent events and the client reads it with `fetch` and a `ReadableStream` (`packages/shared/src/sse.ts`, `useCopilot.ts`). The route runs the LangGraph agent in `app/services/copilot_agent.py`, whose tools (`copilot_tools.py`) read the scored listing, comps and the RAG corpus. It sends a heartbeat while the model thinks, saves each turn, and enforces per-user hourly and daily chat limits and the LLM budget. Thumbs up or down is stored through `/api/v1/feedback`.

### Proactive search

1. You save a search (`/api/v1/preferences`, web "Searches" page).
2. Celery beat fires `scrape_listings` in `app/worker.py` every `SCRAPE_INTERVAL_HOURS` (default 2). It groups saved searches so one Apify scrape per (car, area) is shared between users.
3. Results are normalised (`app/services/proactive.py` drops anything that is not clearly that car) and each listing is queued on `score`, where the same `Analyzer` the API uses scores it.
4. Matching listings are written to `alerts`, unique per (user, listing), so a retry or a second run cannot double-send.
5. The `notify` queue sends an email through `app/clients/email.py` (plain SMTP), and the dashboard shows an alert banner.
6. Failures retry with backoff and finally land in the `failed_jobs` dead-letter table.

## Key decisions and trade-offs

- **Deterministic scoring.** Scores are pure functions, so they are testable, explainable and stable between runs. The cost is that the LLM only supplies structured signals (for example "seller mentions rust"), and a formula can be wrong in ways a model would paper over. When the LLM feeds a score it extracts signals and Python maps them to a number.
- **One LLM gateway.** Every chat and embedding call goes through `LLMService`, which reads the model per tier from settings, logs tokens and cost to `llm_usage`, and enforces a $5/day circuit breaker that returns HTTP 503 with a reset time. Spend is counted in a Redis counter in front of the `llm_usage` sum; Postgres stays the record and is the fallback if Redis is down. The breaker fails closed, per-user quotas fail open.
- **Repository pattern, no ORM.** asyncpg plus one repository class per entity. Handlers and services contain no SQL, and every query is tested against a real Postgres (`make test-db`). The cost is writing the SQL by hand.
- **Pydantic to OpenAPI to TypeScript.** Pydantic models are the single source of truth; `make gen-types` dumps the OpenAPI spec and generates `packages/api-types/api.ts`. `make check` fails if the generated file is stale.
- **SSE over POST, not WebSocket.** The chat is one request with a one-way stream, so plain HTTP is enough, works through ordinary proxies and needs no connection state.
- **RAG over Reddit and NHTSA complaints.** A corpus of Reddit posts and NHTSA complaint narratives is chunked, embedded and stored in pgvector, with filtered retrieval by make, model and year. A RAGAS context-recall gate on a golden question set guards retrieval changes.
- **Celery with three queues.** `scrape`, `score` and `notify` are separate so a slow scrape cannot block email. Tasks use late acks and are idempotent (scoring is cached by URL, alerts are unique per user and listing), so redelivery is safe.
- **Extension service-worker transport.** The content script never sees the auth token. It messages the service worker, which makes the authenticated call. The page's own JavaScript cannot reach the token.
- **Alembic owns the schema.** Migrations are hand-written, never edited once applied; RLS policies are a migration too.
- **Infrastructure earned its way in.** Redis and Celery arrived only in the phase that needed them.

## Evaluation

- **Scoring golden set:** 50 cases in `tests/test_scoring_regression.py` with expected score ranges, plus direction checks (a lower price must not lower the Deal Score, more complaints must not raise the Risk Score). Cases 21-50 are snapshots of current behaviour, accepted by the owner as-is, not independently derived answers.
- **RAG golden set:** 50 questions in `eval/golden_rag_questions.json`, scored with RAGAS in `tests/test_rag_eval.py`. The gate is context_recall >= 0.70. Measured on all 50 with a live judge: context_recall 0.707 (precision 0.808), a thin margin over the gate. The original 20 score 0.758; the 30 added later are unreviewed and average about 0.67. Nothing was tuned to pass.
- **Test counts:** 264 pytest, 85 extension Vitest, 28 web Vitest, 12 extension Playwright e2e (real Chromium against fixtures and an API stub), 4 web Playwright e2e (real API and Postgres).

## Run it locally

You need Docker, Python 3.13, Node 20+ and an OpenAI key only if you want real LLM calls. No Supabase, Apify or SMTP account is needed.

```bash
python3.13 -m venv .venv && source .venv/bin/activate && pip install -r requirements-dev.txt
npm install

make local-up      # Postgres (pgvector) and Redis in Docker, then migrations
make local-auth    # dev-only stand-in for Supabase Auth (separate terminal)
make local-api     # API on :8000 (separate terminal)
npm run dev --workspace web      # web app on :5173
```

`scripts/dev_openai.py` is a stand-in for OpenAI and Apify (set `OPENAI_BASE_URL=http://localhost:54331/v1` and `APIFY_BASE_URL=http://localhost:54331`) so the end-to-end tests run for free. `docker compose --profile app up` also runs the API, the Celery worker and beat, and Flower on `localhost:55550` from the production image. `make build-ext` produces an unpacked extension in `extension/dist`.

Makefile targets:

| Target | What it does |
| --- | --- |
| `make test` | pytest plus Vitest for extension and web |
| `make lint` | ruff, eslint, `tsc --noEmit` |
| `make gen-types` | regenerate TypeScript types from the OpenAPI spec |
| `make check` | lint, unit tests, and a check that generated types are fresh |
| `make test-db` | every repository query against a real Postgres |
| `make e2e`, `make e2e-web` | extension and web app in a real browser, free |
| `make verify` | `check` + `test-db` + `e2e` + `e2e-web`; run before calling work done |
| `make eval` | integration and RAGAS suites; calls real APIs and costs money |
| `make e2e-live` | real extension against the real API and live sites; a few cents of OpenAI |

## Configuration

Copy `.env.example` to `.env`; each key has a comment saying where to get it. Required: `DATABASE_URL`, `SUPABASE_URL`, `OPENAI_API_KEY`. Optional:

- `APIFY_TOKEN`: proactive search scraping. Without it the worker has nothing to scrape.
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `ALERT_FROM`: alert email. Unset means the email is logged, not sent.
- `EIA_API_KEY`: state gas prices. Unset means a national estimate.
- `REDIS_URL`: unset means in-memory counters and no worker.
- `LANGSMITH_*`: tracing. Model names, the daily budget and the similarity threshold also have defaults.

## Status and limitations

- Not deployed. The intended targets are Railway (API, workers), Vercel (web) and Supabase, but none is set up.
- The original Supabase project has not been restored, so nothing here has run against hosted Supabase. Local runs use the dev auth stand-in.
- Live Apify and SMTP are untested. The Apify actors' response shape is covered by mocks and by `scripts/dev_openai.py`. At the default 2 hour interval one search costs roughly $0.60 a day in Apify credit.
- The mileage sub-score differs from the formula in the product requirements doc; which one is right is waiting on an owner decision.
- Scoring golden cases 21-50 are snapshots of current output (accepted by the owner). They catch unintended change, not wrong formulas. The Deal Score mileage sub-score deliberately uses mileage only, not the PRD's price-deviation formula (see `scoring/deal_score.py`).
- Known scoring weaknesses: missing data can lift the Risk Score toward "low risk", and a suspiciously cheap price can score as a great deal.
- The reliability sub-score is effectively off until a model-level reliability source exists, because no Reddit chunk is tagged with a model.
- fueleconomy.gov MPG lookups are tested with a mock only.
