# Deploying AutoAgent

Nothing here has been run against real hosting yet. Each step names what to check.

## 1. Database (Supabase)
1. Create a project (or restore the paused one). Enable the `vector` extension.
2. `DATABASE_URL=<session-pooler-or-direct URL> alembic upgrade head` (migrations 0001-0009).
3. Existing `listings` rows from before migration 0009 hold the status text with literal quote
   characters; if you have any, run `UPDATE listings SET status = 'active' WHERE status = '''active''';`
4. Load the RAG corpus: `PYTHONPATH=. python scripts/embed_chunks.py` (about $0.06 of embeddings).

## 2. API, worker and beat (Railway)
One image (`Dockerfile`), three services with different start commands. Redis from Upstash or
Railway; set `REDIS_URL` on all three.

| Service | Start command | Notes |
|---|---|---|
| api | image default (uvicorn) | health check path `/health`; set `FORWARDED_ALLOW_IPS` to the proxy range |
| worker | `celery -A app.worker worker -Q scrape,score,notify --concurrency=2` | |
| beat | `celery -A app.worker beat --schedule=/tmp/celerybeat-schedule` | exactly one replica |

Variables: everything in `.env.example` that is not commented out, plus `SUPABASE_URL`,
`CORS_ORIGINS` (JSON list including the web app's URL), `WEB_URL`. Optional: `APIFY_TOKEN` (turns
proactive search on; about $0.60/day per saved search at the 2h default, raise `SCRAPE_INTERVAL_HOURS`
to spend less), `SMTP_*`, `EIA_API_KEY`.

## 3. Web app (Vercel)
Import the repo; `vercel.json` sets the build. Environment: `VITE_API_ORIGIN`, `VITE_SUPABASE_URL`,
`VITE_SUPABASE_ANON_KEY`.

## 4. Extension
`VITE_API_ORIGIN=https://<api> VITE_SUPABASE_URL=... VITE_SUPABASE_ANON_KEY=... VITE_WEB_APP_URL=https://<web> make zip-ext`
builds `extension/autoagent-extension.zip` (the build refuses to run without the origins).
Load `extension/dist` unpacked to try it, or upload the zip to the Chrome Web Store.

## 5. GitHub
Repo secrets `DATABASE_URL`, `OPENAI_API_KEY`, `SUPABASE_URL` enable `.github/workflows/eval.yml`
(nightly RAGAS gate and copilot sample); without them it fails on purpose.

## Deployed on Vercel (free; what is live)
- **API:** `scripts/deploy_api.sh --prod` stages `app/`, `scoring/` and `requirements.txt` and deploys them as the
  `autoagent-api` project (https://autoagent-api.vercel.app). Runtime env vars live in that project: `DATABASE_URL`
  (Supabase **transaction pooler**, port 6543), `SUPABASE_URL`, `OPENAI_API_KEY`, `CORS_ORIGINS`, `WEB_URL`, and
  `DB_POOL_MIN=1`, `DB_POOL_MAX=3`, `DB_STATEMENT_CACHE_SIZE=0` (the session pooler allows only 15 clients, and
  each serverless instance would hold 10 of them).
- **Web:** `autoagent-web` project, deployed from the repo root (https://autoagent-web.vercel.app). `VITE_*` values are
  passed as build env at deploy time.
- **Not running:** the Celery worker and beat (no Redis, no `APIFY_TOKEN`, no SMTP), so proactive search and alert emails
  are off. Per-process counters and quotas apply without `REDIS_URL`; on serverless each instance counts separately.
