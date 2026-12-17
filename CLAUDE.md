# CLAUDE.md

Guidance for Claude Code in this repository. Read this file at the start of every session, then `PROGRESS.md` (where we are), then the current phase in `docs/BUILD_PLAN.md`.

## What this project is

AutoAgent is an AI-powered used-car research assistant and a portfolio project for SWE / AI-engineering internships. Two surfaces:
- **Chrome extension (MV3, TypeScript/React):** shows a scorecard (Deal Score, Risk Score, True Monthly Cost) and a streaming AI copilot directly on Craigslist and Cars.com listing pages.
- **Web app (React/Vite/Tailwind):** saved-listings dashboard, compare view, proactive search alerts.

**Mode: build, then explain.** The project was originally run as a slow learning curriculum. It is now in build mode: build the system straight through, phase by phase, without waiting for Charan to learn each concept first. Explanation still matters. Charan (no prior experience with agent harnesses or full-project TypeScript) must be able to explain and defend every part of this system in a technical interview, so every deliverable includes an explanation (see "Explaining the project").

## Source documents

- `docs/prd.md` — product requirements: scoring formulas (Appendix A), schema (§9.1), indexes (§9.4), auth (§10), eval (§11), rate limits (§12), caching (§12.4), data sources (§14), extension (§15), endpoints (§16), decision log (§21).
- `docs/BUILD_PLAN.md` — the ordered phases you execute, with checkpoints.
- `docs/syllabus.md` — the original learning syllabus. Background only; BUILD_PLAN.md replaces it as the execution order.
- `PROGRESS.md` — running log you maintain.
- `docs/INTERVIEW_GUIDE.md` — living explanation of the whole system (see below).

**Precedence:** this file > BUILD_PLAN.md > prd.md > syllabus.md. If the code contradicts a doc, or the docs contradict each other, the code is the current truth: report the conflict at the next checkpoint rather than silently "fixing" toward the doc.

## Current state

<!-- Update at every checkpoint. -->
Everything in BUILD_PLAN.md through Phase 8 is built and merged to `main` (checkpoints were waived by the owner for the one-shot build). Nothing is deployed. See README.md for the architecture, DEPLOY.md for hosting steps, PROGRESS.md for per-phase notes and the review triage table.

- **API:** FastAPI (`app/main.py`), asyncpg repositories, one `LLMService` gateway (timeouts, usage logging, $5/day breaker backed by a Redis counter), `Analyzer` shared by the API and the worker, SSE copilot (LangGraph), preferences and alerts routes. Auth: Supabase JWTs via JWKS.
- **Worker:** Celery queues scrape/score/notify, beat every 2h, Apify + SMTP clients, dead-letter `failed_jobs`.
- **Data:** Alembic migrations 0001-0009; pgvector RAG over Reddit + NHTSA complaints.
- **Scoring:** pure functions in `scoring/`; 50-case regression set (cases 21-50 are owner-accepted snapshots; the mileage sub-score deliberately differs from PRD Appendix A step 4).
- **Clients:** `packages/shared` (UI, API client, transport), MV3 extension, web app.
- **Models:** mini tier `gpt-4.1-mini`, full tier `gpt-5.4-nano`, RAGAS judge `gpt-4.1-mini` (OpenAI retired the `*-nano` defaults).
- **Eval:** RAGAS context_recall 0.707 over 50 questions (gate 0.70).

Open items for the owner: Deal Score mileage sub-score vs PRD Appendix A, review of golden cases/questions, restoring Supabase, live Apify/SMTP, deployment.

## Non-negotiable architecture rules

1. **Scores are deterministic.** The LLM never outputs a Deal / Risk / Cost number or sub-score. The LLM's jobs are:
   - extracting features from text into Pydantic schemas
   - explanation narratives
   - copilot conversation
   - seller drafts
   - comparison narratives

   If LLM output must feed a score, the LLM extracts *structured signals* and a pure Python function maps them to a number.
2. **Language boundary.** Anything that calls an LLM, touches the vector store, or runs as a background job is Python. Anything a user sees or clicks is TypeScript.
3. **Pydantic is the single source of truth for data shapes.** FastAPI generates the OpenAPI spec, and openapi-typescript generates the TS types from it. After any change to request/response models, run `make gen-types`. Never hand-edit generated files.
4. **Repository pattern, no ORM.** asyncpg plus one repository class per domain entity. Route handlers and services never contain SQL.
5. **Alembic owns the schema.** Every change is a new hand-written migration (no autogenerate). Never edit an applied migration. Migrations that drop or rewrite data require a checkpoint.
6. **One LLM gateway.** Every chat and embedding call goes through `LLMService` (to be extended into the gateway in Phase 1). The gateway:
   - reads the model per tier from settings, so the provider stays swappable via env
   - logs tokens and cost to `llm_usage`
   - enforces the $5/day circuit breaker (HTTP 503 with `reset_at`)

   No direct SDK calls elsewhere. Offline scripts (embedding, eval) also log usage.
7. **Every external call** has a timeout, is cached per PRD §12.4, and degrades gracefully: label results "estimated" or "insufficient data" instead of failing the request.
8. **Frameworks.** Keep the existing raw-OpenAI-SDK extraction; don't migrate it to LangChain. Use LangChain only for the retriever wrapper and agent tooling, and LangGraph for the copilot agent.
9. **No MCP inside the product** (PRD §17). You may use MCP tools yourself while developing.
10. **Streaming is SSE over POST.** The browser's `EventSource` only supports GET, so the TS client consumes the stream with `fetch` + `ReadableStream` (or `@microsoft/fetch-event-source`). This supersedes PRD §8.1/§8.3's "EventSource". Do not switch to WebSockets.
11. **Infrastructure earns its way in** (PRD §3). Don't add Redis, Celery, or any new service before the phase that needs it.

## Tech stack

- **Backend:** Python 3.13, FastAPI, Uvicorn, asyncpg, Pydantic v2 + pydantic-settings, OpenAI SDK, pgvector, Alembic, scipy, slowapi, LangSmith, RAGAS. Later phases add LangChain/LangGraph (Phase 3) and Redis + Celery (Phase 6).
- **Frontend:** TypeScript (strict), React 18, Vite, TailwindCSS, Zustand, Chrome Extension MV3, Vitest + React Testing Library.
- **Infra:** Supabase (Postgres + pgvector + Auth), Railway (API and workers), Vercel (web app), GitHub Actions, Upstash Redis (from Phase 6).
- **Models:** `gpt-5-nano` currently, for everything. Models are set per tier in settings (`LLM_MODEL_MINI` for extraction/explain/drafts, `LLM_MODEL_FULL` for the copilot and comparisons). Ask Charan before changing defaults.

## Working rules

- **Execute phases in order** from BUILD_PLAN.md. Use the task list. Re-read the phase before starting it.
- **Don't gold-plate.** Build what BUILD_PLAN.md and the PRD specify. Record good ideas in PROGRESS.md under "Later".
- **Test tooling.**
  - Backend uses pytest. Tests that need a real DB or API keys (and may cost money) are marked `@pytest.mark.integration` and excluded by default.
  - Frontend uses Vitest + RTL.
  - Unit tests mock all network calls.
- **Never make tests pass by weakening them.** Do not lower eval thresholds, loosen golden-case ranges, delete golden cases, or skip tests to get green. Stop and ask instead.
- **Git.**
  - Each phase gets a branch (`phase-N-short-name`) off `main`. Each feature gets a branch off the phase branch and a small PR back into it: one feature per PR.
  - Use conventional commit messages (`feat:`, `fix:`, `test:`, `chore:`, `docs:`).
  - Commit very often: every test written, every test passing, every small refactor, every file or logical unit changed, and before switching tasks or running anything risky. If more than ~15 minutes or ~50 changed lines have passed since the last commit, stop and commit. Many tiny commits beat a few big ones; never leave a working tree dirty at the end of a turn.
  - After a feature PR merges into the phase branch, delete its branch locally and on the remote. Only `main` and the current phase branch should exist at rest.
  - Never force-push, push to `main`, or rewrite history. The phase branch merges to `main` only after Charan approves at a checkpoint.
- **Secrets.** Never read, print, or commit `.env`. Keep `.env.example` complete, with a comment on where to get each value. If a needed key is missing, stop and tell Charan which one.
- **Cost guard.** Before any single operation likely to cost more than **$1** in API spend (bulk embedding, full RAGAS runs, Apify runs), stop, give an estimate, and wait for a yes. Prefer small dry runs first.
- **Dependencies.** Pin versions in the dependency file. Before using a library API you're not sure of, check current docs rather than relying on memory. RAGAS, LangGraph, langchain-*, CRXJS, and the OpenAI SDK change often.
- **Escalate stuck errors.** If the same error survives 2 genuinely different fix attempts, stop and report what you tried.

## Working agreement

- **Test first.** When asked to build a feature or do a task, first write a test that represents the intended end result, then work until it passes.
- **Regression checks.** Before calling work done, run the relevant tests (`make check` for anything cross-cutting) to confirm changes are non-breaking.
- **Periodic commits.** Commit at each meaningful step (test written, test passing, refactor done, doc updated), small and focused, one logical change per commit. A commit per file group beats one commit per feature. Check `git status` before ending every turn.

## Style

- **Python:**
  - ruff for linting and formatting; type hints everywhere.
  - Config via a pydantic-settings `Settings` class. No `os.environ[...]` scattered through modules, and no hardcoded URLs or model names.
  - No global state: inject dependencies (pool, gateway, clients, repos) via FastAPI `Depends()` or constructor arguments.
- **TypeScript:**
  - `strict: true`, ESLint, code organized by feature folder (`src/features/<name>/`).
  - No business logic in React components; put it in hooks, stores, or plain modules.
  - State and API models are immutable.
- Small PRs, one feature each.
- **Comments:** keep the existing style of explanatory comments that state the *why*, especially where a line connects to a system design concept.

## Skills

- Always use the `/ponytail` skill when writing or changing code.

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- For codebase questions, first run `graphify query "<question>"` when graphify-out/graph.json exists. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- Each clone runs `graphify hook install` once. The post-commit hook then rebuilds the code graph on every commit. Doc changes need `/graphify --update` by hand.
- `graphify-out/` and `.claude/settings.local.json` are local and gitignored. `.claude/settings.json` is shared and holds the graphify nudge hooks, so keep it.

## Checkpoints — when to STOP and wait for Charan

Stop and wait for an explicit reply at:
- Every 🛑 in BUILD_PLAN.md (end of each phase, plus a few mid-phase gates).
- Before any deploy, adding any paid service, a destructive migration, or a change to scoring formulas, weights, or thresholds.
- Whenever a step needs a manual action from Charan (loading the extension in Chrome, a dashboard setting, creating an account, adding a GitHub secret).
- When the PRD looks wrong or contradicts the code.

**Checkpoint message format:**
1. **Done:** what was built (short bullets, link files).
2. **How it works:** a plain-language walkthrough of what was just built:
   - what each new component does
   - how a request or job flows through it, step by step
   - where it sits in the overall architecture (which service it runs on, what it talks to)

   Show the relevant slice of the architecture diagram.
3. **Decisions I made:** each with the rationale, the alternative rejected, and the trade-off accepted, written so Charan can repeat it in an interview. Flag any that connect to a classic system design interview concept.
4. **Interview prep:** 3–5 questions an interviewer would likely ask about this phase, each with a concise answer. Include "what breaks at 100x scale?" and "what would you change?"
5. **Test status:** pytest / vitest / eval results with numbers.
6. **Needs you:** manual steps, keys, or verification, as a numbered checklist.
7. **Next:** what the next phase or task will do.

Then stop. Do not start the next phase until Charan says go.

## Explaining the project

Charan must be able to explain the entire system to an interviewer, so explanation is part of every deliverable, not an afterthought.

- **Per task:** when a task is done, add a short entry to `PROGRESS.md`: what was built, why it's built that way, how it connects to the rest of the system, files touched, and open issues.
- **Per phase:** the checkpoint message follows the format above.
- **Living guide:** maintain `docs/INTERVIEW_GUIDE.md`, updated at every checkpoint, always reflecting the current system. It contains:
  - A one-paragraph pitch and a 2-minute walkthrough of the whole project.
  - A Mermaid architecture diagram covering every service (extension, web app, FastAPI, Celery workers/Beat, Supabase, Redis, Apify, OpenAI, LangSmith, Vercel, Railway) and the data flows between them. Mark services not yet built as "planned".
  - A component glossary: for each component, what it is, what it does in AutoAgent, and why it was chosen over alternatives (use PRD §21's decision log as the base).
  - End-to-end request traces:
    - (a) opening a listing in the extension through to the rendered scorecard
    - (b) a copilot question through to the streamed answer
    - (c) a proactive search run through to the alert email
  - The decision log with alternatives and trade-offs.
  - Scaling and failure-mode answers: 100x traffic, an external API going down, cost spikes, stale data.
  - Likely interview questions with answers.
- **Explanation style:**
  - Start from first principles in plain language.
  - Use a concrete analogy before introducing jargon, and define each term the first time it appears.
  - Anchor every concept to AutoAgent's actual code and architecture.
  - When Charan asks "why", give the architectural reasoning, not just the code.

## Commands

```bash
source .venv/bin/activate          # activate venv (Python 3.13)
uvicorn app.main:app --reload      # dev server
alembic upgrade head               # run migrations
alembic revision -m "description"  # new hand-written migration (no autogenerate)
alembic downgrade -1               # roll back one step
pytest                             # unit tests (integration excluded by default after Phase 0)
pytest -m integration              # DB/API tests incl. RAGAS eval — costs money, see cost guard
```

Makefile targets (created in Phase 0):
- `make dev` — run the API locally.
- `make test` — unit tests, backend and frontend.
- `make eval` — integration and eval suites (costs money).
- `make migrate` — `alembic upgrade head`.
- `make gen-types` — dump OpenAPI from the app without a running server, then regenerate the TS types.
- `make lint` — ruff + eslint + `tsc --noEmit`.
- `make check` — lint + unit tests + types freshness check (`gen-types` then `git diff --exit-code`). Run before calling cross-cutting work done.
