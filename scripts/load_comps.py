"""Load scraped Craigslist asking prices (data/comps_craigslist.jsonl) into market_comps.

Real prices replace the random dev seed as the Deal Score baseline. Safe to rerun: a row that is
already present (same year/make/model/price/mileage bucket, no source listing) is skipped.

    PYTHONPATH=. python scripts/load_comps.py [path] [--dry-run]
"""

import asyncio
import json
import sys

import asyncpg

from app.config import get_settings


def to_row(d: dict) -> tuple | None:
    """(make, model, year, mileage_bucket, price) or None if the scrape looks implausible."""
    try:
        make, model, year = d["make"], d["model"], int(d["year"])
        price, mileage = float(d["price"]), int(d["mileage"])
    except (KeyError, TypeError, ValueError):
        return None
    if not make or not model or not 1980 <= year <= 2030:
        return None
    if not 1_500 <= price <= 150_000 or not 0 <= mileage <= 400_000:
        return None
    return make, model, year, round(mileage / 10_000) * 10_000, price


async def main(path: str, dry_run: bool) -> None:
    rows = [r for line in open(path) if line.strip() if (r := to_row(json.loads(line)))]
    print(f"{len(rows)} valid rows in {path}")
    if dry_run:
        return
    pool = await asyncpg.create_pool(get_settings().DATABASE_URL, min_size=1, max_size=2)
    added = 0
    async with pool.acquire() as conn:
        for make, model, year, bucket, price in rows:
            exists = await conn.fetchval(
                "SELECT 1 FROM market_comps WHERE make=$1 AND model=$2 AND year=$3 "
                "AND mileage_bucket=$4 AND price=$5 AND source_listing_id IS NULL",
                make, model, year, bucket, price,
            )  # fmt: skip
            if not exists:
                await conn.execute(
                    "INSERT INTO market_comps (make, model, year, mileage_bucket, price) "
                    "VALUES ($1, $2, $3, $4, $5)",
                    make, model, year, bucket, price,
                )  # fmt: skip
                added += 1
    await pool.close()
    print(f"inserted {added} new comps ({len(rows) - added} already present)")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    asyncio.run(main(args[0] if args else "data/comps_craigslist.jsonl", "--dry-run" in sys.argv))
