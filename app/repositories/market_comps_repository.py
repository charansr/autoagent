from dataclasses import dataclass

import asyncpg


@dataclass
class MarketComp:
    id: str
    make: str
    model: str
    year: int
    price: float
    mileage_bucket: int | None
    geo_hash: str | None


class MarketCompsRepository:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def get_comps(
        self,
        make: str,
        model: str,
        year: int,
        limit: int = 50,
    ) -> list[MarketComp]:
        # Queries the self-populating market_comps table for comparable
        # listings. In Phase 2 this gains geo_hash and mileage_bucket
        # filters for the Deal Score percentile calculation. For now we
        # return all comps for the YMM so /analyze has real data to show.
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, make, model, year, price, mileage_bucket, geo_hash
                FROM market_comps
                WHERE make = $1 AND model = $2 AND year = $3
                LIMIT $4
                """,
                make,
                model,
                year,
                limit,
            )
        return [MarketComp(**dict(row)) for row in rows]

    async def add_from_listing(
        self, listing_id: str, make: str, model: str, year: int, price: float, mileage: int
    ) -> None:
        """A scored listing becomes a comp for future listings (PRD 7.1). Call AFTER scoring so a
        listing is never compared with itself; the unique index makes repeats a no-op."""
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO market_comps (make, model, year, mileage_bucket, price, source_listing_id)
                VALUES ($1, $2, $3, $4, $5, $6::uuid)
                ON CONFLICT DO NOTHING
                """,
                make,
                model,
                year,
                round(mileage / 10_000) * 10_000,  # same 10k buckets as the seed data
                price,
                listing_id,
            )
