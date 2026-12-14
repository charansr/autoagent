"""Live copilot smoke test: real Postgres, real OpenAI (a few cents). Run with `-m integration -s`
to see the transcript. Seeds a listing + scorecard, chats twice, then cleans up."""

import uuid

import asyncpg
import pytest

from app.clients.nhtsa import NHTSAClient
from app.config import get_settings
from app.repositories.copilot_repository import CopilotRepository
from app.repositories.embedding_repository import EmbeddingRepository
from app.repositories.listing_repository import ListingRepository
from app.repositories.market_comps_repository import MarketCompsRepository
from app.repositories.scores_repository import ScoresRepository
from app.repositories.usage_repository import UsageRepository
from app.services.copilot_agent import run_copilot
from app.services.copilot_tools import ToolContext
from app.services.llm import LLMService
from tests.dbutil import ensure_user


@pytest.mark.integration
async def test_two_turn_session_on_a_seeded_listing():
    settings = get_settings()
    pool = await asyncpg.create_pool(
        dsn=settings.DATABASE_URL, min_size=1, max_size=3
    )  # Supabase session pooler has few slots
    llm = LLMService(settings, UsageRepository(pool))
    nhtsa = NHTSAClient()
    listing_repo, scores_repo = ListingRepository(pool), ScoresRepository(pool)
    copilot = CopilotRepository(pool)
    user_id = await ensure_user(pool)
    listing = await listing_repo.create(
        url=f"https://example.test/smoke/{uuid.uuid4()}", platform="craigslist",
        title="2018 Honda Civic LX", price=17500, year=2018, make="Honda", model="Civic",
        mileage=62000, description="2018 Honda Civic LX, one owner, clean title, no accidents.",
    )  # fmt: skip
    scores = await scores_repo.create(
        listing.id, 62.0, 71.0, 640.0,
        {"deal": {"score": 62}, "risk": {"score": 71}, "cost": {"total": 640}},
    )  # fmt: skip
    ctx = ToolContext(
        listing=listing, scores=scores, user_id=user_id, llm=llm, nhtsa=nhtsa,
        comps_repo=MarketCompsRepository(pool),
        embedding_repo=EmbeddingRepository(pool, settings.SIMILARITY_THRESHOLD),
        listing_repo=listing_repo, scores_repo=scores_repo,
    )  # fmt: skip
    session, history = str(uuid.uuid4()), []
    try:
        for question in [
            "What are the common problems with this car?",
            "Draft a message to the seller.",
        ]:
            print(f"\n>>> {question}")
            final = None
            async for ev in run_copilot(llm, ctx, history, question):
                if ev["type"] in ("tool_start", "tool_end"):
                    print(f"  [{ev['type']}] {ev['name']} {ev.get('args', '')}")
                elif ev["type"] == "final":
                    final = ev
            print(f"<<< {final['content']}")
            assert final["content"].strip()
            await copilot.add_turn(
                user_id=user_id, listing_id=listing.id, session_id=session, role="assistant",
                content=final["content"], tool_calls=final["tool_calls"], model=settings.LLM_MODEL_FULL,
            )  # fmt: skip
            history = await copilot.history(user_id, session)
        assert len(history) == 2
    finally:
        await pool.execute("DELETE FROM copilot_turns WHERE session_id = $1::uuid", session)
        await pool.execute("DELETE FROM scores WHERE listing_id = $1::uuid", listing.id)
        await pool.execute("DELETE FROM listings WHERE id = $1::uuid", listing.id)
        await nhtsa.close()
        await pool.close()
