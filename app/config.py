import os
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Single source of config. Everything else receives this by injection
    (FastAPI Depends / constructor args) instead of reading os.environ."""

    # extra="ignore": .env also holds LANGSMITH_*/LANGCHAIN_* vars that LangSmith reads itself.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str
    OPENAI_API_KEY: str
    SUPABASE_URL: str

    # Model per tier, so the provider/model is swappable via env (CLAUDE.md rule 6).
    LLM_MODEL_MINI: str = "gpt-4.1-mini"  # extraction, explain, drafts
    LLM_MODEL_FULL: str = "gpt-5.4-nano"  # copilot, comparisons
    EMBEDDING_MODEL: str = "text-embedding-3-small"  # 1536 dims; must match the corpus

    LLM_TIMEOUT_S: float = 30  # per OpenAI request; the SDK default is 600s
    DAILY_LLM_BUDGET_USD: float = 5.0
    # Free key from eia.gov/opendata; without it fuel cost uses a national estimate.
    EIA_API_KEY: str | None = None
    # Connection pool. Defaults are asyncpg's. Behind Supabase's transaction pooler (port 6543, what
    # serverless needs: each instance would otherwise hold 10 of the session pooler's 15 slots) use
    # DB_POOL_MIN=1, DB_POOL_MAX=3, DB_STATEMENT_CACHE_SIZE=0 (it cannot keep prepared statements).
    DB_POOL_MIN: int = 10
    DB_POOL_MAX: int = 10
    DB_STATEMENT_CACHE_SIZE: int = 100
    # Redis holds quotas, the spend counter and the Celery queues. Without it (local dev) the
    # API keeps counters in memory and there is no background worker.
    REDIS_URL: str | None = None
    # Per-user daily quotas (PRD §12.2). Chat has its own hourly and daily caps below.
    QUOTA_ANALYSES_PER_DAY: int = 20
    QUOTA_COMPARISONS_PER_DAY: int = 10
    QUOTA_DRAFTS_PER_DAY: int = 20
    # Proactive search (the Celery worker). Without APIFY_TOKEN nothing is scraped.
    APIFY_TOKEN: str | None = None
    APIFY_BASE_URL: str = "https://api.apify.com"  # tests point this at a stub
    APIFY_CRAIGSLIST_ACTOR: str = "fmchisti/craigslist-vehicles-scraper"
    APIFY_CARS_ACTOR: str = "fmchisti/cars-com-scraper"
    SCRAPE_INTERVAL_HOURS: float = 2
    SCRAPE_MAX_ITEMS: int = 10  # per search; about $0.025 a run at $2.50 per 1,000
    APIFY_MAX_CHARGE_USD: float = 0.10  # hard cap Apify enforces per run
    MAX_SEARCHES_PER_USER: int = 5
    # Alert email over SMTP. Unset SMTP_HOST = the email is only logged.
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    ALERT_FROM: str = "AutoAgent <alerts@example.com>"
    WEB_URL: str = "http://localhost:5173"  # for links in emails
    # Browsers enforce CORS on the web app. The extension's service worker is exempt via
    # host_permissions, so only web origins (dev + prod Vercel URL) belong here.
    CORS_ORIGINS: list[str] = ["http://localhost:5173"]
    # Per-user /chat caps (user messages): stops one user eating the shared daily budget.
    CHAT_LIMIT_PER_HOUR: int = 30
    CHAT_LIMIT_PER_DAY: int = 150
    # USD per 1M tokens as (input, output). Prices drift, so they live in config.
    LLM_PRICES: dict[str, tuple[float, float]] = {
        "gpt-5-nano": (0.05, 0.40),
        "gpt-5.4-nano": (0.20, 1.25),  # copilot tier (third-party-reported price; verify)
        "gpt-4.1-mini": (0.40, 1.60),  # mini tier (third-party-reported price; verify)
        "gpt-4.1-nano": (0.10, 0.40),  # RAGAS judge
        "text-embedding-3-small": (0.02, 0.0),
    }
    # Unknown model => assume expensive, so a typo'd model name can't make spend look free.
    LLM_PRICE_FALLBACK: tuple[float, float] = (5.0, 15.0)
    # Minimum cosine similarity for a retrieved chunk to count as reliable.
    SIMILARITY_THRESHOLD: float = 0.60

    # LangSmith reads these straight from os.environ, so get_settings() exports them
    # (pydantic-settings doesn't populate os.environ from .env on its own).
    # Current names are LANGSMITH_*; the older LANGCHAIN_* are still honoured.
    LANGSMITH_TRACING: str | None = None
    LANGSMITH_API_KEY: str | None = None
    LANGSMITH_PROJECT: str | None = None
    LANGCHAIN_TRACING_V2: str | None = None
    LANGCHAIN_API_KEY: str | None = None
    LANGCHAIN_PROJECT: str | None = None

    def cost_usd(self, model: str, prompt_tokens: int, completion_tokens: int) -> float:
        p_in, p_out = self.LLM_PRICES.get(model, self.LLM_PRICE_FALLBACK)
        return (prompt_tokens * p_in + completion_tokens * p_out) / 1_000_000

    @property
    def jwks_url(self) -> str:
        return f"{self.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    for name in (
        "LANGSMITH_TRACING",
        "LANGSMITH_API_KEY",
        "LANGSMITH_PROJECT",
        "LANGCHAIN_TRACING_V2",
        "LANGCHAIN_API_KEY",
        "LANGCHAIN_PROJECT",
    ):
        if (value := getattr(settings, name)) is not None:
            os.environ.setdefault(name, value)
    return settings
