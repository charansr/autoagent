"""Celery: every two hours, scrape -> score -> match -> alert.

  celery -A app.worker worker -Q scrape,score
  celery -A app.worker worker -Q notify    # separate, so a slow scrape can't hold up email
  celery -A app.worker beat                # exactly one

Each stage has its own queue. Tasks are safe to
run twice: scoring is cached by URL and an alert is unique per (user, listing)."""

import asyncio
import logging
from datetime import UTC, datetime
from types import SimpleNamespace

import asyncpg
from celery import Celery, Task

from app.clients.apify import ApifyClient
from app.clients.email import Mailer
from app.clients.fuel import FuelClient
from app.clients.nhtsa import NHTSAClient
from app.config import Settings, get_settings
from app.repositories.alerts_repository import AlertsRepository
from app.repositories.embedding_repository import EmbeddingRepository
from app.repositories.failed_jobs_repository import FailedJobsRepository
from app.repositories.listing_repository import ListingRepository
from app.repositories.market_comps_repository import MarketCompsRepository
from app.repositories.preferences_repository import PreferencesRepository
from app.repositories.reliability_repository import ReliabilityRepository
from app.repositories.scores_repository import ScoresRepository
from app.repositories.usage_repository import UsageRepository
from app.services.analysis import Analyzer, ListingPayload
from app.services.budget import Budget
from app.services.counters import make_counters
from app.services.llm import LLMService
from app.services.proactive import Search, matches, normalize, plan_searches, search_url

logger = logging.getLogger(__name__)
_settings = get_settings()

celery = Celery("autoagent", broker=_settings.REDIS_URL or "redis://localhost:6379/0")
celery.conf.update(
    task_routes={
        "app.worker.scrape_listings": {"queue": "scrape"},
        "app.worker.scrape_search": {"queue": "scrape"},
        "app.worker.score_listing": {"queue": "score"},
        "app.worker.send_alert": {"queue": "notify"},
    },
    beat_schedule={
        "proactive-search": {
            "task": "app.worker.scrape_listings",
            "schedule": _settings.SCRAPE_INTERVAL_HOURS * 3600,
            # After downtime, drop the backlog instead of running every missed fan-out at once.
            "options": {"expires": _settings.SCRAPE_INTERVAL_HOURS * 3600},
        }
    },
    task_ignore_result=True,
    # Acknowledge after the work, so a killed worker's task is redelivered (tasks are idempotent).
    task_acks_late=True,
    task_reject_on_worker_lost=True,  # late acks alone do not cover a killed pool process
    worker_prefetch_multiplier=1,
    task_time_limit=330,
)


async def build_context(settings: Settings) -> SimpleNamespace:
    pool = await asyncpg.create_pool(
        dsn=settings.DATABASE_URL, min_size=1, max_size=4, command_timeout=30
    )
    usage = Budget(UsageRepository(pool), make_counters(settings.REDIS_URL))
    analyzer = Analyzer(
        listings=ListingRepository(pool),
        comps=MarketCompsRepository(pool),
        scores=ScoresRepository(pool),
        nhtsa=NHTSAClient(),
        llm=LLMService(settings, usage),
        embeddings=EmbeddingRepository(pool, settings.SIMILARITY_THRESHOLD),
        reliability=ReliabilityRepository(pool),
        fuel=FuelClient(settings.EIA_API_KEY),
    )
    apify = None
    if settings.APIFY_TOKEN:
        apify = ApifyClient(
            settings.APIFY_TOKEN,
            {"craigslist": settings.APIFY_CRAIGSLIST_ACTOR, "cars_com": settings.APIFY_CARS_ACTOR},
            settings.SCRAPE_MAX_ITEMS,
            settings.APIFY_MAX_CHARGE_USD,
            base_url=settings.APIFY_BASE_URL,
        )
    return SimpleNamespace(
        settings=settings,
        usage=usage,
        analyzer=analyzer,
        apify=apify,
        prefs=PreferencesRepository(pool),
        alerts=AlertsRepository(pool),
        failed=FailedJobsRepository(pool),
        mailer=Mailer(
            settings.SMTP_HOST,
            settings.SMTP_PORT,
            settings.SMTP_USER,
            settings.SMTP_PASSWORD,
            settings.ALERT_FROM,
        ),
    )


# One event loop and one set of connections per worker process, built on first use.
_runner: asyncio.Runner | None = None
_ctx: SimpleNamespace | None = None


def run(job):
    global _runner

    async def go():
        global _ctx
        if _ctx is None:
            _ctx = await build_context(_settings)
        return await job(_ctx)

    _runner = _runner or asyncio.Runner()
    return _runner.run(go())


class DeadLetterTask(Task):
    def on_failure(self, exc, task_id, args, kwargs, einfo):
        error = f"{type(exc).__name__}: {exc}"
        try:
            run(lambda ctx: ctx.failed.record(self.name, list(args), error))
        except Exception:  # the database itself may be what failed
            logger.exception("could not record failed task %s (%s)", self.name, error)


def task(max_retries: int):
    return celery.task(
        base=DeadLetterTask,
        autoretry_for=(Exception,),
        retry_backoff=True,
        max_retries=max_retries,
    )


def _enqueue(task, *args) -> None:
    """A broker blip here must not retry the parent: that would repeat paid scrapes. The next
    beat tick picks up what was missed (scoring is cached, alerts are unique)."""
    try:
        task.delay(*args)
    except Exception as e:
        logger.warning("could not enqueue %s: %s", task.name, type(e).__name__)


@task(max_retries=2)
def scrape_listings():
    async def job(ctx):
        if ctx.apify is None:
            logger.warning("APIFY_TOKEN is not set; proactive search is off")
            return []
        return plan_searches(await ctx.prefs.active())

    for search in run(job):
        _enqueue(scrape_search, search.as_dict())


@task(max_retries=1)  # every retry is another paid scraper run
def scrape_search(search: dict):
    s = Search(**search)

    async def job(ctx):
        items = await ctx.apify.search(s.platform, search_url(s.platform, s))
        return [p for p in (normalize(i, s) for i in items) if p]

    for payload in run(job):
        _enqueue(score_listing, payload.model_dump(), s.preference_ids, s.zip_code)


class _BudgetSpent(Exception):
    pass


@task(max_retries=3)
def score_listing(payload: dict, preference_ids: list[str], zip_code: str):
    listing = ListingPayload(**payload)

    async def job(ctx):
        async def gate():  # the same $5/day breaker the API obeys
            if await ctx.usage.spend_since(_today()) >= ctx.settings.DAILY_LLM_BUDGET_USD:
                raise _BudgetSpent

        try:
            result = await ctx.analyzer.analyze(listing, zip_code=zip_code, before_spend=gate)
        except _BudgetSpent:
            logger.warning("daily LLM budget reached; listing left unscored")
            return []
        to_email = []
        for pref in await ctx.prefs.active(preference_ids):
            if matches(pref, listing, result.scores):
                alert_id = await ctx.alerts.create(pref.user_id, result.listing_id, pref.id)
                if alert_id and pref.notify_email:
                    to_email.append(alert_id)
        return to_email

    for alert_id in run(job):
        _enqueue(send_alert, alert_id)


def _today():
    return datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


@task(max_retries=3)
def send_alert(alert_id: str):
    async def job(ctx):
        alert = await ctx.alerts.claim(alert_id)
        if alert is None:
            return  # already sent
        try:
            ctx.mailer.send(
                alert.email,
                " ".join(f"New match: {alert.title} for ${alert.price:,.0f}".split()),  # header
                f"{alert.title}\n${alert.price:,.0f}\n\n"
                f"Deal score {_score(alert.deal_score)}, risk score {_score(alert.risk_score)} "
                "(both out of 100, higher is better)\n\n"
                f"Scorecard: {ctx.settings.WEB_URL}/cars/{alert.listing_id}\n"
                f"Listing: {alert.url}\n\n"
                f"Change or stop these alerts: {ctx.settings.WEB_URL}/searches\n",
            )
        except Exception:
            await ctx.alerts.release(alert_id)
            raise

    run(job)


def _score(value) -> str:
    return "not available" if value is None else f"{value:.0f}"
