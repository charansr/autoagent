"""
Dev seed script — inserts 20 market comps across 5 YMM combinations.
Run from the project root:
    PYTHONPATH=. python scripts/seed_market_comps.py
"""

import asyncio
import random

import asyncpg

from app.config import get_settings

# 5 YMM (Year / Make / Model) combos — 4 comps each = 20 rows total.
# These are realistic used-car combinations that the Deal Score engine
# will eventually query against when pricing a listing.
YMM_COMBOS = [
    {"year": 2018, "make": "Honda", "model": "Civic"},
    {"year": 2019, "make": "Toyota", "model": "Camry"},
    {"year": 2020, "make": "Ford", "model": "F-150"},
    {"year": 2017, "make": "Chevrolet", "model": "Malibu"},
    {"year": 2021, "make": "Nissan", "model": "Altima"},
]

# Rough price ranges per YMM — keeps the seed data realistic.
# The Deal Score engine compares a listing's price against comps
# for the same YMM, so variance here matters for testing.
PRICE_RANGES = {
    ("Honda", "Civic"): (12_000, 18_000),
    ("Toyota", "Camry"): (15_000, 22_000),
    ("Ford", "F-150"): (22_000, 35_000),
    ("Chevrolet", "Malibu"): (10_000, 16_000),
    ("Nissan", "Altima"): (13_000, 19_000),
}

# A small set of geo hashes representing different metro areas.
# geo_hash is a geohash string — a short code that encodes a lat/lng
# region. We use it as a filter key when finding comps near a user.
GEO_HASHES = ["9q8yy", "dp3wj", "9vg6p", "dqcjq", "9q5cs"]

# Mileage buckets — rounded to nearest 10k, matching how the
# market_comps composite index (make, model, year, mileage_bucket, geo_hash)
# is queried. A listing with 47k miles queries bucket 50000.
MILEAGE_BUCKETS = [20_000, 30_000, 40_000, 50_000, 60_000, 70_000, 80_000]


async def seed():
    pool = await asyncpg.create_pool(dsn=get_settings().DATABASE_URL)

    rows_inserted = 0

    async with pool.acquire() as conn:
        for combo in YMM_COMBOS:
            year = combo["year"]
            make = combo["make"]
            model = combo["model"]
            low, high = PRICE_RANGES[(make, model)]

            # Insert 4 comps per YMM combo.
            # Each comp varies in price, mileage bucket, and geo so the
            # scoring engine has a spread to average against.
            for _ in range(4):
                price = round(random.uniform(low, high), 2)
                mileage_bucket = random.choice(MILEAGE_BUCKETS)
                geo_hash = random.choice(GEO_HASHES)

                await conn.execute(
                    """
                    INSERT INTO market_comps
                        (make, model, year, mileage_bucket, geo_hash, price)
                    VALUES ($1, $2, $3, $4, $5, $6)
                    """,
                    make,
                    model,
                    year,
                    mileage_bucket,
                    geo_hash,
                    price,
                )
                rows_inserted += 1
                print(
                    f"  inserted {year} {make} {model} | ${price:,.2f} | {mileage_bucket:,} mi | {geo_hash}"
                )

    await pool.close()
    print(f"\nDone — {rows_inserted} rows inserted into market_comps.")


if __name__ == "__main__":
    asyncio.run(seed())
