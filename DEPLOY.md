# Deployment

| Component | Host | Built from |
| --- | --- | --- |
| Database and auth | Supabase | `alembic/` |
| API | Vercel (Python runtime), or any container host | `scripts/deploy_api.sh` or `Dockerfile` |
| Web app | Vercel | `vercel.json` |
| Workers and beat | Any container host | `Dockerfile` |
| Redis | Upstash or any Redis | |

`.env.example` documents every variable and where to get it.

## 1. Database

1. Create a Supabase project and enable the `vector` extension.
2. Apply the migrations: `DATABASE_URL=<session pooler URL> alembic upgrade head`
3. Load the retrieval corpus: `PYTHONPATH=. python scripts/embed_chunks.py --dry-run`, then again without `--dry-run`.

## 2. API

### On Vercel

```bash
scripts/deploy_api.sh --prod
```

The script copies `app/`, `scoring/` and `requirements.txt` to a staging directory and deploys them as their own project. Do not connect that project to the Git repository: the root `vercel.json` belongs to the web app, so a Git build installs Node packages instead of Python ones and the function fails to start.

Set `DATABASE_URL`, `SUPABASE_URL`, `OPENAI_API_KEY`, `CORS_ORIGINS` (a JSON list containing the web app's origin) and `WEB_URL`. Each instance opens its own connection pool, so use Supabase's transaction pooler (port 6543) with:

```text
DB_POOL_MIN=1
DB_POOL_MAX=3
DB_STATEMENT_CACHE_SIZE=0
```

Without `REDIS_URL`, each instance counts quotas separately.

### As a container

The image's default command starts the API on `$PORT`. Use `/health` for health checks, and set `FORWARDED_ALLOW_IPS` to the proxy's address range so that rate limits see the real client address.

## 3. Workers

Run the same image with different commands. All of them need `REDIS_URL`.

| Service | Command |
| --- | --- |
| Scrape and score | `celery -A app.worker worker -Q scrape,score --concurrency=2` |
| Notify | `celery -A app.worker worker -Q notify --concurrency=1` |
| Beat (exactly one) | `celery -A app.worker beat --schedule=/tmp/celerybeat-schedule` |

`APIFY_TOKEN` turns scraping on. At the default two-hour interval a saved search costs roughly $0.60 a day; raise `SCRAPE_INTERVAL_HOURS` to spend less. Without `SMTP_HOST`, alert emails are logged instead of sent.

## 4. Web app

Import the repository into Vercel and set `VITE_API_ORIGIN`, `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`.

## 5. Chrome extension

```bash
VITE_API_ORIGIN=https://<api> VITE_SUPABASE_URL=https://<project>.supabase.co \
VITE_SUPABASE_ANON_KEY=<key> VITE_WEB_APP_URL=https://<web> make zip-ext
```

This writes `extension/autoagent-extension.zip` for the Chrome Web Store. To try it locally, load `extension/dist` as an unpacked extension.

## 6. Evaluation workflow

Add the repository secrets `DATABASE_URL`, `OPENAI_API_KEY` and `SUPABASE_URL`, then start the Eval workflow from the Actions tab.
