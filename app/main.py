from contextlib import asynccontextmanager
import os
from dotenv import load_dotenv
from fastapi import FastAPI, Request
import asyncpg
from app.routes.analyze import router as analyze_router
from app.routes.onboard import router as onboard_router
from app.routes.me import router as me_router


load_dotenv()
DATABASE_URL = os.environ["DATABASE_URL"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.pool = await asyncpg.create_pool(dsn=DATABASE_URL)
    yield
    await app.state.pool.close()


app = FastAPI(lifespan=lifespan)
app.include_router(analyze_router)
app.include_router(onboard_router)
app.include_router(me_router)


@app.get("/health")
async def health(request: Request):
    async with request.app.state.pool.acquire() as conn:
        await conn.fetchval("SELECT 1")
    return {"status": "ok"}
