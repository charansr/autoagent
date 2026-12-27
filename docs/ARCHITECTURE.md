# Architecture

AutoAgent has two clients, one API, a set of background workers and one database. This document follows the three main flows through the code, then covers the parts they share.

## Layers

| Layer | Location | Rule |
| --- | --- | --- |
| Routes | `app/routes/` | Validate input, apply auth and limits, call a service. No SQL. |
| Services | `app/services/` | Orchestration and LLM work. No SQL. |
| Scoring | `scoring/` | Pure functions. No I/O. |
| Repositories | `app/repositories/` | All SQL, one class per entity, on asyncpg. |
| Clients | `app/clients/` | One class per external API, each with timeouts. |

FastAPI's `Depends()` provides repositories and services to the routes (`app/dependencies.py`). The workers build the same objects in `app/worker.py`.

## Scoring a listing

```mermaid
sequenceDiagram
  participant CS as Content script
  participant SW as Service worker
  participant API as FastAPI
  participant AN as Analyzer
  participant EXT as NHTSA, OpenAI, fuel APIs
  participant DB as Postgres
  CS->>SW: scraped listing
  SW->>API: POST /api/v1/analyze + JWT
  API->>AN: analyze(listing)
  AN->>DB: scored in the last 24 h?
  alt cached
    DB-->>AN: stored scorecard
  else not cached
    AN->>AN: budget and quota gates
    par concurrently
      AN->>EXT: extract facts, complaints, recalls, MPG, gas price
      AN->>DB: comparable prices
    end
    AN->>AN: pure scoring functions
    AN->>DB: store listing, scores, comp
  end
  AN-->>API: scorecard
  API-->>CS: scorecard
```

- **Scraping** (`extension/src/scrapers/`). Selectors are per-site config and the text parsers are pure functions, so a site redesign is a config change.
- **Limits before spending.** The budget and quota checks run only after a cache miss, so cached scorecards still load when the daily budget is used up.
- **Degradation.** A failed source removes its sub-score and shifts that weight to the others. An NHTSA outage is flagged on the scorecard and cached for 6 hours instead of 24.
- **Comparable prices.** Exact model-year matches when there are at least five. Otherwise the same model within two years, with prices adjusted 7% per year.
- **Complaints.** A car is judged against its own model's neighbouring years. That cancels out popularity: a Camry has many complaints mostly because there are many Camrys.

`POST /api/v1/listings/{id}/explain` turns the stored components into plain English. The result is cached until the scores or the prompt version change.

## The copilot

`POST /api/v1/chat/{listing_id}` returns server-sent events: `token`, `tool_start`, `tool_end`, `done` and `error`. A comment line every 15 seconds keeps proxies from closing a quiet connection.

```mermaid
flowchart LR
  Q[Question] --> M[Model]
  M -->|tool calls| T[Tools]
  T -->|results| M
  M -->|no tool calls| A[Answer]
  T -->|seller draft| A
```

The graph (`app/services/copilot_agent.py`) is built by hand so that every model call goes through the gateway and every limit is explicit:

- At most five tool rounds. After that the model must answer from what it has.
- Repeating the same call with the same arguments ends tool use.
- A tool never raises. A failure becomes an error the model can read and work around.
- A request for a seller message forces the `seller_drafter` tool. Its text goes to the user verbatim, so the model cannot change the computed counter-offer.

| Tool | Purpose |
| --- | --- |
| `vin_lookup` | Decode a VIN with NHTSA |
| `market_pricing` | Price statistics for comparable cars |
| `rag_retrieval` | Search owner complaints and discussions |
| `listing_parser` | Extract facts from pasted text |
| `cost_estimator` | Re-estimate cost for other mileage or age |
| `seller_drafter` | Draft a message with a computed counter-offer |
| `comparison_tool` | Compare with another stored listing |

## Retrieval

`scripts/` fetches NHTSA complaints and Reddit posts, splits them into chunks and embeds them with `text-embedding-3-small`. `EmbeddingRepository.search` filters by make, model and year, ranks by cosine similarity and returns nothing when the best match is below 0.60. An empty result makes the copilot say it has no data instead of guessing.

## Proactive search

```mermaid
flowchart LR
  BEAT[beat] --> P[scrape_listings<br/>group saved searches]
  P --> S[scrape_search<br/>one run per car and area]
  S --> SC[score_listing<br/>same Analyzer as the API]
  SC --> AL[(alerts)]
  AL --> N[send_alert]
  P & S & SC & N -.->|retries exhausted| DL[(failed_jobs)]
```

- Searches for the same car and area share one scraper run, because runs cost money.
- Scraper output is untrusted. Anything that is not clearly the requested car, with a price and mileage, is dropped.
- `alerts` is unique per user and listing, so retries and redelivery cannot send a match twice.
- Email has its own worker process, so slow scrapes do not delay it.

## Shared parts

**LLM gateway** (`app/services/llm.py`). The only place in the app that calls OpenAI. It picks a model per tier from settings and writes tokens and cost to `llm_usage`. A stream abandoned early is logged as an estimate, because its tokens were still paid for.

**Budget** (`app/services/budget.py`). Redis holds the running daily total and Postgres is the record. If Redis is down, the total comes from Postgres. At the limit the API returns 503 with a reset time. Per-user quotas, by contrast, fail open: they are about fairness, not safety.

**Client transport** (`packages/shared`). Both clients use the same React components, API client and SSE parser behind a `Transport` interface. The web app calls the API directly. The extension goes through its service worker, so the auth token never reaches the listing page.

**Types.** `make gen-types` dumps the OpenAPI spec from the Pydantic models and generates `packages/api-types/api.ts`.

**Security.** JWTs are verified against Supabase's published keys, which are refetched when an unknown key ID appears. Queries for user-owned data filter by user, and row-level security backs that up for direct database access. Tokens in the extension live in `chrome.storage.session`.
