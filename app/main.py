from contextlib import asynccontextmanager
import os
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from app.limiter import limiter
import asyncpg
from app.clients.nhtsa import NHTSAClient
from app.services.llm import LLMService
from app.routes.analyze import router as analyze_router
from app.routes.onboard import router as onboard_router
from app.routes.me import router as me_router
from app.routes.explain import router as explain_router

# Limiter is created at module level so the route decorator in analyze.py
# can import it. key_func=get_remote_address means the limit is per IP.
load_dotenv()
DATABASE_URL = os.environ["DATABASE_URL"]
JWKS_URL = "https://rhlwrsncxvtbvkigxdrz.supabase.co/auth/v1/.well-known/jwks.json"


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.pool = await asyncpg.create_pool(dsn=DATABASE_URL)
    async with httpx.AsyncClient() as client:
        response = await client.get(JWKS_URL)
        app.state.jwks = response.json()
    app.state.nhtsa = NHTSAClient()
    app.state.llm = LLMService()
    yield
    await app.state.nhtsa.close()
    await app.state.pool.close()


app = FastAPI(lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.include_router(analyze_router)
app.include_router(onboard_router)
app.include_router(me_router)
app.include_router(explain_router)


@app.get("/health")
async def health(request: Request):
    async with request.app.state.pool.acquire() as conn:
        await conn.fetchval("SELECT 1")
    return {"status": "ok"}
