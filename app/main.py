import time
from contextlib import AsyncExitStack, asynccontextmanager

import asyncpg
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.clients.fuel import FuelClient
from app.clients.nhtsa import NHTSAClient
from app.config import get_settings
from app.dependencies import fetch_jwks
from app.limiter import limiter
from app.repositories.usage_repository import UsageRepository
from app.routes.actions import router as actions_router
from app.routes.analyze import router as analyze_router
from app.routes.chat import router as chat_router
from app.routes.explain import router as explain_router
from app.routes.listings import router as listings_router
from app.routes.me import router as me_router
from app.routes.onboard import router as onboard_router
from app.routes.preferences import router as preferences_router
from app.routes.quota import router as quota_router
from app.services.budget import Budget
from app.services.counters import make_counters
from app.services.llm import LLMService


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.settings = settings
    # AsyncExitStack closes whatever was opened, in reverse, even if a later step fails.
    async with AsyncExitStack() as stack:
        app.state.pool = await asyncpg.create_pool(
            dsn=settings.DATABASE_URL,
            min_size=settings.DB_POOL_MIN,
            max_size=settings.DB_POOL_MAX,
            statement_cache_size=settings.DB_STATEMENT_CACHE_SIZE,
            command_timeout=30,
        )
        stack.push_async_callback(app.state.pool.close)
        app.state.jwks = fetch_jwks(settings.jwks_url)  # raises: without keys nobody can sign in
        app.state.jwks_fetched_at = time.monotonic()
        app.state.nhtsa = NHTSAClient()
        stack.push_async_callback(app.state.nhtsa.close)
        app.state.fuel = FuelClient(settings.EIA_API_KEY)
        stack.push_async_callback(app.state.fuel.close)
        app.state.counters = make_counters(settings.REDIS_URL)
        stack.push_async_callback(app.state.counters.close)
        app.state.usage = Budget(UsageRepository(app.state.pool), app.state.counters)
        app.state.llm = LLMService(settings, app.state.usage)
        yield


app = FastAPI(lifespan=lifespan)
app.state.limiter = limiter
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().CORS_ORIGINS,
    allow_headers=["authorization", "content-type"],
    allow_methods=["*"],
)
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.include_router(analyze_router)
app.include_router(onboard_router)
app.include_router(me_router)
app.include_router(explain_router)
app.include_router(listings_router)
app.include_router(quota_router)
app.include_router(chat_router)
app.include_router(actions_router)
app.include_router(preferences_router)


async def bad_value(request: Request, exc: asyncpg.DataError):
    """A malformed id reaching Postgres is the caller's mistake; don't echo the query back."""
    return JSONResponse(status_code=422, content={"detail": {"error": "Invalid id or value."}})


app.add_exception_handler(asyncpg.DataError, bad_value)


@app.get("/health")
async def health(request: Request):
    async with request.app.state.pool.acquire() as conn:
        await conn.fetchval("SELECT 1")
    return {"status": "ok"}
