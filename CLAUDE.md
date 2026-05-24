# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a FastAPI service that analyzes used-car listings. It accepts listing data (title, price, year, make, model, mileage, description) and is intended to return a `deal_score`, `risk_score`, and `true_monthly_cost`. The scoring engine is not yet implemented — `POST /api/v1/analyze` currently returns a dummy response.

The backing store is PostgreSQL with the `pgvector` extension (for embedding-based similarity search). The `listings` table is defined in `alembic/versions/431a979cc62b_create_v1_table.py` and is still incomplete (no columns).

## Stack

- Python 3.13, FastAPI + Uvicorn, Pydantic v2, SQLAlchemy + asyncpg (async), Alembic migrations
- `pydantic_settings` for config, `sentry_sdk` for error tracking, `python-dotenv` for local env
- No `requirements.txt` — dependencies live in `.venv/`

## Commands

```bash
# Activate venv
source .venv/bin/activate

# Run dev server (auto-reload)
uvicorn app.main:app --reload

# Run migrations
alembic upgrade head

# Generate a new migration
alembic revision --autogenerate -m "description"

# Roll back one step
alembic downgrade -1
```

## Architecture

```
app/main.py          — FastAPI app and all route handlers (single file for now)
alembic/             — Alembic migration environment
  env.py             — connects SQLAlchemy to the DB; update target_metadata here when models are added
  versions/          — migration scripts
alembic.ini          — DB URL (sqlalchemy.url) must be updated from the placeholder before running migrations
```

`alembic.ini` contains a placeholder `sqlalchemy.url = driver://user:pass@localhost/dbname` — set the real connection string (or override via `DATABASE_URL` env var by wiring it in `alembic/env.py`) before running migrations.

When SQLAlchemy models are introduced, import their `Base.metadata` into `alembic/env.py` and assign it to `target_metadata` to enable `--autogenerate`.
