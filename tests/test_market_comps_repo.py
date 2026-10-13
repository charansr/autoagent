"""Real-DB check of the self-populating comps insert (needs DATABASE_URL; cleans up after itself)."""

import uuid

import asyncpg
import pytest

from app.config import get_settings
from app.repositories.listing_repository import ListingRepository
from app.repositories.market_comps_repository import MarketCompsRepository

pytestmark = pytest.mark.integration


async def test_listing_becomes_a_comp_once():
    pool = await asyncpg.create_pool(
        get_settings().DATABASE_URL, min_size=1, max_size=2
    )  # session pooler has few slots
    make, model = "ZzTestMake", "ZzTestModel"
    try:
        rec = await ListingRepository(pool).create(
            url=f"https://example.test/comps/{uuid.uuid4()}", platform="craigslist",
            title="t", price=8000, year=2005, make=make, model=model, mileage=123_456,
            description="d",
        )  # fmt: skip
        comps = MarketCompsRepository(pool)
        for _ in range(2):  # second call must be a no-op
            await comps.add_from_listing(rec.id, make, model, 2005, 8000, 123_456)
        rows = await comps.get_comps(make, model, 2005)
        assert [(float(r.price), r.mileage_bucket) for r in rows] == [(8000.0, 120_000)]
    finally:
        await pool.execute("DELETE FROM market_comps WHERE make = $1", make)
        await pool.execute("DELETE FROM listings WHERE make = $1", make)
        await pool.close()
