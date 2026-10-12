# PROGRESS

Running log, newest first. Format per task: what, why, connections, files, open issues.

## Phase 0 — Audit and hygiene (in progress; Checkpoint 0 pending)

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
