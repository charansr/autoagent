# PROGRESS

Status: Phases 0–2 built and merged to `main`. Next: Phase 3 (copilot backend), after Checkpoint 2 approval.

Running log, newest first. Format per task: what, why, connections, files, open issues.

## Phase 2 — Finish and harden RAG (done; Checkpoint 2 pending Charan's approval; merged to `main`)

- **Deterministic reliability (item 1, done).** `scoring/reliability.py`: `ReliabilitySignals` (0–3 severity per component, safety_critical, systemic, confidence) and pure `reliability_subscore(signals, complaint_count)` → 0–100 or `None` (confidence < 0.5 → sub-score excluded, weight redistributed). `LLMService.score_reliability` is replaced by `extract_reliability_signals`; the LLM no longer picks the number (rule 1). Penalty constants are a first draft (component weights 8/5/2.5 per severity point, ×1.25 systemic, −15 safety-critical, penalty scaled 0.6–1.0 by complaint count up to 10) and **need Charan's approval**. Files: `scoring/reliability.py`, `app/services/llm.py`, `app/routes/analyze.py`, `tests/test_reliability.py`.
- **Signals cache (done).** Migration `0003_reliability_signals` (applied) + `ReliabilityRepository`, 30-day TTL, keyed by lowercased make/model/year. `/analyze` skips the vector search and the LLM call on a hit. Integration test `tests/test_reliability_repo.py`.
- **Retriever (done).** `app/services/retriever.py` `ListingRetriever(BaseRetriever)`, pinned to one vehicle, embeds through the gateway. `langchain-core==1.4.1` pinned. Unit test with fakes.
- **EXPLAIN finding.** The HNSW index is *not* used: the planner picks `ix_embeddings_make_model` (btree) and sorts ~50–400 filtered rows exactly (0.5 ms warm). That is the right plan: HNSW with a post-filter could drop the right-YMM rows (lower recall), whereas the selective metadata pre-filter gives exact top-k. HNSW only matters if a (make, model) ever holds tens of thousands of rows. Not changing anything.
- **Corpus coverage finding (mid-phase gate, resolved: Charan chose to add models).** Raw NHTSA chunks span only 28 make/models and 243 (make, model, year) groups, and every group is already embedded up to the cap of 50. So coverage gaps are not "unembedded chunks", they are (a) depth beyond the cap and (b) makes/models outside these 28 that no file covers. Current DB is 231 MB of the 500 MB free tier (about 17 KB/row incl. HNSW), so about 15k more rows fit.

- **Corpus expansion (item 2, done; approved by Charan).** `fetch_nhtsa_complaints.py --extra` fetched 22 more models (53,252 chunks, gitignored in `data/`). `embed_chunks.py` now dedupes by content md5 (no migration; replaces the per-source skip) and has `--dry-run`. Embedded 8,143 new chunks for about $0.023. Cleaned the DB: deleted 7 junk-year Reddit rows (off-topic, years 1955–2027) and 10 duplicate rows. Embeddings table: 20,749 rows; database 371 MB of 500 MB, so about 7k more rows fit. I skipped the unique-index migration: the dedupe check lives in the script.
- **RAGAS after expansion (item 4, partly done).** 20/20 questions got contexts; context_recall 0.925 (gate 0.70), context_precision 0.769 (informational). Before expansion: 0.933 / 0.805. Small drop, probably judge noise plus more candidate rows per make/model. Judge spend is now logged to `llm_usage` (121 rows, $0.021 per run), which closes the Phase 1 open item about the unverified hook. Not done: logging runs as LangSmith experiments, because there is no LangSmith API key in the environment.

- **Golden set to 20 (item 5, done).** Cases 16–20 added with Charan's approval (no VIN, rare model with 3 comps, $2,500 extreme low price, no comps at all, poor RAG reliability). The original 15 are unchanged: none passes a reliability score, so their Risk Scores did not move. Known weaknesses, not fixed: missing data lifts Risk toward "Low" (case 16 = 83), and a suspiciously cheap price scores as a great deal (case 18 = 86). Candidates for a later formula change that needs a checkpoint.
- **LangSmith (item 4, done).** `.env` uses `LANGSMITH_*` names but `get_settings()` only exported `LANGCHAIN_*`, so tracing was silently off since Phase 0. Now both name sets are exported; the eval's aggregate run (`rag-eval-aggregate`) reaches LangSmith (verified by reading it back). Run-to-run judge noise is large: same corpus gave recall 0.925 then 0.983, precision 0.769 then 0.751. Treat single runs as ±0.05.

## Phase 1 — LLM gateway and cost guardrails (built and merged into the phase branch; Checkpoint 1 approved 2026-10-11, phase not yet merged to `main`)

Branch `phase-1-llm-gateway`; everything landed through PR #12 (feature branch deleted). Phase 1 plan items 1–4 are all done.

- **Gateway logging.** `LLMService(settings, usage_repo)` writes a `llm_usage` row after every chat/embedding call (user_id, endpoint, model, tokens, cost). Cost = tokens × per-model price from `Settings.LLM_PRICES`; unknown models use a pessimistic fallback so the breaker can't be blinded by a typo. A logging failure is logged, never raised. New `embed_batch`; `scripts/embed_chunks.py` and the RAG eval now go through the gateway. Files: `app/services/llm.py`, `app/repositories/usage_repository.py`, `app/config.py`.
- **Circuit breaker.** `require_llm_budget` dependency sums today's (UTC) `llm_usage.cost_usd` via the `created_at` index; at or above `DAILY_LLM_BUDGET_USD` it returns 503 `{error, reset_at}`; warns at 80%. Called inside `/analyze` and `/explain` after the cache check, so free cache hits keep working at the cap. Why Postgres: no new infra (rule 11); Redis replaces the SUM in Phase 6.
- **Endpoints.** `GET /api/v1/listings/{id}` (listing + scorecard + components + cached explanation), `GET /api/v1/quota` (per-IP `/analyze` window read from slowapi's storage, plus spend vs budget). `ANALYZE_LIMIT` shared between the decorator and `/quota`. Types regenerated.
- **Tests.** `tests/test_gateway.py` (14): cost math, row written, logging failure tolerated, trips at budget, 80% warning, resets next UTC day, both new endpoints, cache hit served at the cap, 401 without a token on all four routes. 77 unit tests total, `make check` green. Set `asyncio_mode = auto` in `pytest.ini`.
- **RAGAS judge spend.** RAGAS judge calls are captured by an httpx response hook in `tests/test_rag_eval.py` and flushed to `llm_usage` (endpoint `eval:ragas-judge`; `gpt-4.1-nano` priced in `LLM_PRICES`). Not exercised yet: it only runs in the paid eval.
- **Auth.** `/analyze`, `/explain`, `/listings/{id}`, `/quota` now require a Supabase JWT (`get_current_user_id`); `user_id` flows into `llm_usage`. `UsageRepository.log` looks the user up so a not-yet-onboarded user is stored as NULL instead of failing the FK and losing the cost row. Verified against the real DB (smoke row inserted and removed). Per-IP limit kept as a backstop. Extension must send the token (Phase 4).
- **Open:** (1) the RAGAS hook was verified in Phase 2 (121 rows, $0.021 per run); (2) cost uses prompt/completion tokens only (reasoning tokens of gpt-5-nano are already inside completion_tokens).

## Phase 0 — Audit and hygiene (done; Checkpoint 0 approved 2026-10-11)

Decisions: `docs/` stays gitignored; similarity threshold stays 0.60; models stay `gpt-5-nano`; types stay in `packages/api-types/`.

Branch `phase-0-hygiene`; one PR per item, merged into it.

- **Dependencies (#2).** `requirements.txt` (direct deps, `==` pinned) and `requirements-dev.txt`. Why: a fresh clone or a deploy couldn't install the app. Verified in a clean venv (63 tests pass). Open: transitive deps float.
- **Settings (#4).** `app/config.py` pydantic-settings `Settings` + cached `get_settings()`. Models per tier, embedding model, budget and similarity threshold all come from env. `LLMService(settings)` and `EmbeddingRepository(pool, threshold)` take config by constructor; alembic, scripts and the eval test use `get_settings()`. Why: CLAUDE.md rule 6/Style (no hardcoded URLs or models, no `load_dotenv` scattered). Files: `app/config.py`, `app/main.py`, `app/dependencies.py`, `app/services/llm.py`, `app/repositories/embedding_repository.py`, `alembic/env.py`, `scripts/*`, `tests/test_rag_eval.py`, `tests/test_config.py`. Open: `SUPABASE_URL` must be the base project URL (the JWKS URL is derived from it).
- **pytest (#3)**, **gitignore (#1)**, **ruff (#5)**, **Makefile + OpenAPI dump (#6)**, **.env.example (#7)**, **graphify hooks (#8)**. `make check` is green. `api.ts` was stale and has been regenerated.
- **Audit** in `docs/AUDIT.md` and **interview guide** in `docs/INTERVIEW_GUIDE.md` (both under the gitignored `docs/`; see the Checkpoint 0 question).

## Later (ideas, not scheduled)

- Drop the redundant `ix_listings_url_hash` / `ix_scores_listing_id` indexes (the UNIQUE constraints already index them).
- Fix `listings.status` default (stored with literal quotes) in a new migration.
- Make `/analyze` atomic (listing + scores in one transaction) and add a 24h TTL to its cache.
- Distinguish "NHTSA failed" from "NHTSA returned nothing" so errors don't read as clean history.
