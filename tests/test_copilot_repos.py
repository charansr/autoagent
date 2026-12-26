"""Copilot, feedback and saved-listing repositories against a real Postgres (no OpenAI, free).
Seeds 3 listings for an existing user, exercises each repo, then deletes everything."""

import uuid
from datetime import datetime, timedelta

import asyncpg
import pytest

from app.config import get_settings
from app.repositories.copilot_repository import CopilotRepository
from app.repositories.feedback_repository import FeedbackRepository
from app.repositories.listing_repository import ListingRepository
from app.repositories.saved_listings_repository import SavedListingsRepository
from tests.dbutil import ensure_user


@pytest.mark.integration
async def test_copilot_feedback_saved_sql():
    pool = await asyncpg.create_pool(
        dsn=get_settings().DATABASE_URL, min_size=1, max_size=3
    )  # Supabase session pooler has few slots
    user_id = await ensure_user(pool)
    other_user = str(uuid.uuid4())
    listing_repo, copilot = ListingRepository(pool), CopilotRepository(pool)
    feedback, saved = FeedbackRepository(pool), SavedListingsRepository(pool)
    listings = [
        await listing_repo.create(
            url=f"https://example.test/repos/{uuid.uuid4()}", platform="craigslist",
            title=f"repo test {i}", price=10000 + i, year=2018, make="Honda", model="Civic",
            mileage=60000, description="repo test",
        )
        for i in range(3)
    ]  # fmt: skip
    ids = [str(rec.id) for rec in listings]
    session = str(uuid.uuid4())
    try:
        # copilot_turns: insert, history order/limit/scoping, ownership lookup
        t1 = await copilot.add_turn(user_id=user_id, listing_id=ids[0], session_id=session,
                                    role="user", content="q1")  # fmt: skip
        t2 = await copilot.add_turn(user_id=user_id, listing_id=ids[0], session_id=session,
                                    role="assistant", content="a1",
                                    tool_calls=[{"name": "vin_lookup"}], model="m")  # fmt: skip
        assert [h["content"] for h in await copilot.history(user_id, session)] == ["q1", "a1"]
        assert [h["content"] for h in await copilot.history(user_id, session, limit=1)] == ["a1"]
        assert await copilot.history(other_user, session) == []
        assert await copilot.get_listing_id(user_id, t2) == ids[0]
        assert await copilot.get_listing_id(other_user, t2) is None

        # rate-limit window: counts only this user's 'user' messages, oldest first to expire
        n, oldest = await copilot.user_message_window(user_id, timedelta(hours=1))
        assert n >= 1 and oldest is not None
        assert await copilot.user_message_window(other_user, timedelta(hours=1)) == (0, None)

        # feedback: upsert keeps one row per (user, turn) and updates the rating
        await feedback.upsert(user_id, ids[0], t1, 1, None)
        await feedback.upsert(user_id, ids[0], t1, -1, "bad")
        rows = await pool.fetch(
            "SELECT rating, comment FROM feedback WHERE copilot_turn_id=$1::uuid", t1
        )
        assert [(r["rating"], r["comment"]) for r in rows] == [(-1, "bad")]

        # saved_listings: idempotent save, keyset paging newest-first, unsave
        for lid in ids:
            await saved.save(user_id, lid)
        await saved.save(user_id, ids[0])  # duplicate is a no-op
        assert await saved.exists(user_id, ids[0])
        assert not await saved.exists(other_user, ids[0])
        page1 = await saved.page(user_id, 2, None)
        assert len(page1) == 2
        last = page1[-1]
        page2 = await saved.page(user_id, 2, (last["saved_at"], str(last["id"])))
        assert isinstance(page1[0]["saved_at"], datetime)
        got = [str(r["id"]) for r in page1 + page2 if str(r["id"]) in ids]
        assert sorted(got) == sorted(ids) and len(got) == 3  # no gaps, no repeats
        await saved.unsave(user_id, ids[0])
        assert ids[0] not in [str(r["id"]) for r in await saved.page(user_id, 50, None)]
    finally:
        await pool.execute("DELETE FROM feedback WHERE listing_id = ANY($1::uuid[])", ids)
        await pool.execute("DELETE FROM saved_listings WHERE listing_id = ANY($1::uuid[])", ids)
        await pool.execute("DELETE FROM copilot_turns WHERE listing_id = ANY($1::uuid[])", ids)
        await pool.execute("DELETE FROM listings WHERE id = ANY($1::uuid[])", ids)
        await pool.close()
