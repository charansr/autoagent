# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Project Is

AutoAgent is an AI-powered used car research assistant. It's a portfolio project with a dual goal: (1) ship a complete, functional system and (2) deeply learn system design, AI engineering, and full-stack development through building. I have no prior experience with agent harnesses or TypeScript for a full project.

## My Learning Goal

I am learning system design through practice — every implementation decision maps to a system design concept. When helping me:
- Explain the system design reasoning behind decisions, not just the code
- Flag when something connects to a system design interview concept
- Don't over-engineer — build for current phase scope, not future phases
- If I'm on Phase 1, don't introduce Phase 3 concepts prematurely
- When I ask "why", give me the architectural reasoning

## How the Syllabus Works

I follow a code-first learning loop: DO THIS (build) → LEARN JUST ENOUGH (read only what's needed) → understand the SYSTEM DESIGN CONCEPT behind it → verify at CHECKPOINT. I do NOT front-load reading. I learn by building. See `docs/syllabus.md` for the full phased plan.

## Architecture (Key Decisions)

- **Dual-language**: Python backend (AI/data) + TypeScript frontend (extension/web app). Mirrors how real AI companies are structured.
- **API boundary**: FastAPI generates OpenAPI spec → openapi-typescript generates TS types. Python is the single source of truth for all data shapes.
- **Scoring is deterministic**: Pure Python functions compute Deal Score, Risk Score, True Monthly Cost. NO LLM in the scoring loop. LLM only extracts features and explains scores.
- **Database**: Supabase Postgres via asyncpg + repository pattern (no ORM). pgvector for RAG embeddings. Alembic in raw-SQL mode for migrations.
- **Auth**: Supabase Auth (GoTrue) issues JWTs. FastAPI validates. RLS enforces row-level access.
- **Eval harness**: RAGAS metrics + pytest golden set + LangSmith tracing. CI gates block regressions.
- **Cost control**: $5/day LLM circuit breaker. gpt-5-nano for structured tasks, gpt-5-nano only for copilot.

## Scope

- **v1 (weeks 1-10)**: Extension + FastAPI + deterministic scoring + RAG copilot + eval harness. No Redis, no Celery.
- **v2 (weeks 11-16)**: Celery + Redis + proactive search + LangChain 7-tool agent + expanded eval.
- **v3 (weeks 17-20)**: Stripe billing + tier-gated middleware.

## Tech Stack

- **Backend**: Python 3.13, FastAPI, Uvicorn, asyncpg (no ORM), Pydantic v2, pydantic_settings, OpenAI, pgvector, RAGAS, LangSmith, Alembic
- **Frontend** (Phase 4+): TypeScript, React 18, Vite, TailwindCSS, Zustand, Chrome Extension MV3
- **Infra**: Supabase (Postgres + Auth), Railway, Vercel, GitHub Actions

## Current State

<!-- UPDATE THIS as you progress through phases -->
- **Phase**: 1 (API Skeleton + Database + Auth)
- **Working**: POST /api/v1/analyze endpoint exists but returns dummy response
- **In progress**: Database schema migration (listings table defined but incomplete), asyncpg connection pool setup
- **Not started**: NHTSA integration, LLM feature extraction, auth, repository classes, scoring engine

## Commands

```bash
source .venv/bin/activate          # Activate venv
uvicorn app.main:app --reload      # Run dev server
alembic upgrade head               # Run migrations
alembic revision -m "description"  # New migration (raw SQL, not autogenerate)
alembic downgrade -1               # Roll back one step
```

## Reference Docs

- `docs/prd.md` — Full product requirements, scoring formulas, database schema, API specs, architecture decision log
- `docs/syllabus.md` — Phased learning plan with system design concepts per phase