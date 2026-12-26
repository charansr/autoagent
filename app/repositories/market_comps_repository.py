from dataclasses import dataclass, field

import asyncpg

# Price is brought to the listing's model year at ~7% value per year (a typical used-car
# depreciation rate; a documented approximation, not a fitted curve).
YEAR_ADJUST = 1.07
WINDOW = 2
MIN_EXACT = 5


def adjust_price(price: float, comp_year: int, year: int) -> float:
    return price * YEAR_ADJUST ** (year - comp_year)


@dataclass
class CompSet:
    prices: list[float] = field(default_factory=list)  # year-adjusted
    mileages: list[int] = field(default_factory=list)
    exact_count: int = 0
    nearby: bool = False  # True when nearby model years were used to reach a usable sample
    years_used: list[int] = field(default_factory=list)


def build_comp_set(rows: list[dict], year: int) -> CompSet:
    """Exact-year comps if there are enough; otherwise the same model within +-2 model years,
    each price adjusted to this listing's year."""
    exact = [r for r in rows if r["year"] == year]
    if len(exact) >= MIN_EXACT:
        chosen, nearby = exact, False
    else:
        chosen = [r for r in rows if abs(r["year"] - year) <= WINDOW]
        nearby = len(chosen) > len(exact)
    return CompSet(
        prices=[adjust_price(float(r["price"]), r["year"], year) for r in chosen],
        mileages=[r["mileage_bucket"] for r in chosen if r["mileage_bucket"]],
        exact_count=len(exact),
        nearby=nearby,
        years_used=sorted({r["year"] for r in chosen}),
    )


class MarketCompsRepository:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def get_comp_set(
        self, make: str, model: str, year: int, *, exclude_listing_id: str | None = None
    ) -> CompSet:
        """Comparable asking prices. Pass exclude_listing_id when re-scoring a stored listing, so
        it is not compared with its own earlier entry."""
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT year, price, mileage_bucket FROM market_comps
                WHERE lower(make) = lower($1) AND lower(model) = lower($2)
                  AND year BETWEEN $3::int - $4::int AND $3::int + $4::int
                  AND ($5::uuid IS NULL OR source_listing_id IS DISTINCT FROM $5::uuid)
                LIMIT 300
                """,
                make,
                model,
                year,
                WINDOW,
                exclude_listing_id,
            )
        return build_comp_set([dict(r) for r in rows], year)

    async def add_from_listing(
        self, listing_id: str, make: str, model: str, year: int, price: float, mileage: int
    ) -> None:
        """A scored listing becomes a comp for future listings. Repeats update its price."""
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO market_comps (make, model, year, mileage_bucket, price, source_listing_id)
                VALUES ($1, $2, $3, $4, $5, $6::uuid)
                ON CONFLICT (source_listing_id) WHERE source_listing_id IS NOT NULL
                DO UPDATE SET price = EXCLUDED.price, mileage_bucket = EXCLUDED.mileage_bucket
                """,
                make,
                model,
                year,
                round(mileage / 10_000) * 10_000,  # same 10k buckets as the seed data
                price,
                listing_id,
            )
