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
