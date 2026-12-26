# AutoAgent

[![CI](https://github.com/charansr/autoagent/actions/workflows/ci.yml/badge.svg)](https://github.com/charansr/autoagent/actions/workflows/ci.yml)

**An AI research assistant for used-car buyers.** AutoAgent reads a Craigslist or Cars.com listing and answers three questions: is the price good, is the car risky, and what will it really cost per month? It runs as a Chrome extension on the listing page and as a web app for saving, comparing and tracking cars.

![Listing page: scorecard, score explanation, copilot answer and seller draft](assets/screenshots/listing.png)

*A demo listing. The explanation, copilot answer and seller draft are unedited model output; the complaints come from NHTSA data through retrieval.*

## Highlights

- **The LLM never produces a score.** It extracts structured facts from listing text. Pure Python functions turn those facts into numbers that can be tested and reproduced.
- **An agent with hard limits.** The LangGraph copilot has seven typed tools, at most five tool rounds and duplicate-call detection. Counter-offers are computed in Python, and the model cannot reword them.
- **RAG with metadata filtering.** About 20,700 chunks of NHTSA complaints and Reddit posts sit in pgvector, filtered by make, model and year before ranking. Retrieval is scored with RAGAS on 50 questions.
- **LLM spend is bounded.** Every call goes through one gateway that logs tokens and cost and stops at a daily budget, including calls the user abandons mid-stream.
- **One scoring pipeline, two entry points.** The API and the Celery workers share the same `Analyzer`, so a car scores the same wherever it is seen.
- **Types flow end to end.** Pydantic models generate the OpenAPI spec, which generates the TypeScript types. CI fails if they drift.

## Architecture

```mermaid
flowchart LR
  subgraph Clients
    EXT[Chrome extension<br/>MV3, React]
    WEB[Web app<br/>React, Vite]
  end
  subgraph Backend
    API[FastAPI]
    BEAT[Celery beat]
    WORKER[Celery workers<br/>scrape, score, notify]
  end
  subgraph Data
    PG[(Postgres + pgvector)]
    REDIS[(Redis)]
  end
  EXT -->|REST, SSE| API
  WEB -->|REST, SSE| API
  API --> PG
  API --> REDIS
  API --> OAI[OpenAI]
  API --> GOV[NHTSA, EIA,<br/>fueleconomy.gov]
  BEAT --> REDIS --> WORKER
  WORKER --> PG
  WORKER --> OAI
  WORKER --> GOV
  WORKER --> APIFY[Apify scrapers]
  WORKER --> SMTP[Email]
```

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) follows each request through the system. [docs/ENGINEERING_NOTES.md](docs/ENGINEERING_NOTES.md) covers design decisions, benchmarks and known limitations.

## Tech stack

| Layer | Technology |
| --- | --- |
| API | Python 3.13, FastAPI, Pydantic v2, asyncpg |
| Data | Postgres 16, pgvector, Alembic, row-level security |
| AI | OpenAI, LangGraph, LangChain retriever, RAGAS, LangSmith |
| Background jobs | Celery, Redis, Apify, SMTP |
| Extension | Chrome Manifest V3, TypeScript (strict), React 18, Shadow DOM |
| Web | React 18, Vite, Tailwind CSS, Zustand |
| Auth | Supabase Auth, ES256 JWTs verified against the JWKS |
| Quality | pytest, Vitest, React Testing Library, Playwright, ruff, ESLint, GitHub Actions |

## How it works

**Scoring a listing.** The extension scrapes the page and sends it to `POST /api/v1/analyze`. The API gathers its inputs concurrently: facts extracted by the LLM, NHTSA complaint counts, comparable prices, MPG and local gas price. The functions in [`scoring/`](scoring) compute the results. If a source is down, its sub-score is left out and the scorecard says so.

| Score | Built from |
| --- | --- |
| **Deal** (0-100) | Price percentile against comparable cars, days on market, mileage |
| **Risk** (0-100, higher is safer) | Complaints against the same model's neighbouring years, owner count, accident history |
| **True monthly cost** | Loan, fuel, insurance, maintenance, depreciation |

**Asking the copilot.** `POST /api/v1/chat/{listing_id}` streams server-sent events while the agent looks up prices, searches owner complaints, decodes VINs, re-estimates costs, compares cars or drafts a message to the seller.

**Proactive search.** Users save a search. Celery beat scrapes on a schedule, scores new listings, matches them against saved preferences and emails each match once.

| Dashboard | Saved searches |
| --- | --- |
| ![Dashboard with an alert for a new match](assets/screenshots/dashboard-alert.png) | ![Saved searches](assets/screenshots/searches.png) |

## Testing and evaluation

| Suite | What it covers |
| --- | --- |
| 275 pytest unit tests | Scoring, agent loop, gateway, budget, quotas, worker |
| 50 golden scoring cases | Expected score ranges, plus checks that each input moves its score the right way |
| 10 integration tests | Repository SQL and the full analysis pipeline on real Postgres |
| 102 Vitest tests | Extension and web components, scrapers, auth, streaming |
| 16 Playwright tests | The real extension in Chromium; the web app with a real API, Postgres, Redis and Celery worker |
| RAGAS, 50 questions | Context recall 0.707, precision 0.808 (gate: recall of at least 0.70) |

CI runs everything except RAGAS, which calls a paid model and is started by hand. It also runs every migration up, down and up again, and builds the Docker image.

## Run it locally

You need Docker, Python 3.13 and Node 22. No cloud accounts are required; local stand-ins cover auth, OpenAI and Apify.

```bash
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt && npm install
cp .env.example .env          # then add an OpenAI key for real answers

make local-up                 # Postgres and Redis in Docker, then migrations
make local-auth               # auth stand-in          (separate terminal)
make local-api                # API on :8000           (separate terminal)
npm run dev --workspace web   # web app on :5173
```

`make build-ext` writes an unpacked extension to `extension/dist`. `make check` runs lint, unit tests and the type-freshness check, and `make verify` adds the database and browser suites. Deployment is covered in [DEPLOY.md](DEPLOY.md).

## Repository layout

```text
app/                 FastAPI app and Celery workers
  routes/            HTTP handlers
  services/          Analyzer, LLM gateway, copilot agent and tools, budget, quotas
  repositories/      All SQL, one class per entity
  clients/           NHTSA, fuel, Apify, SMTP
scoring/             Pure scoring functions, no I/O
alembic/versions/    Hand-written migrations
extension/           Chrome extension
web/                 Web app
packages/shared/     API client, SSE parser and UI used by both clients
packages/api-types/  TypeScript types generated from OpenAPI
eval/                RAG golden questions
scripts/             Corpus pipeline, benchmarks, local stand-ins
tests/               Backend tests
```
