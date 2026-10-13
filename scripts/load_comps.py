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
    conn = await asyncpg.connect(get_settings().DATABASE_URL)
    # One round trip (the pooler dropped a connection during ~100 sequential inserts). unnest +
    # NOT EXISTS keeps it idempotent: rows already present are skipped, so a rerun is safe.
    makes, models, years, buckets, prices = (list(c) for c in zip(*rows, strict=True))
    added = await conn.fetchval(
        """
        WITH ins AS (
            INSERT INTO market_comps (make, model, year, mileage_bucket, price)
            SELECT n.make, n.model, n.year, n.bucket, n.price
            FROM unnest($1::text[], $2::text[], $3::int[], $4::int[], $5::numeric[])
                 AS n(make, model, year, bucket, price)
            WHERE NOT EXISTS (
                SELECT 1 FROM market_comps c
                WHERE c.make = n.make AND c.model = n.model AND c.year = n.year
                  AND c.mileage_bucket = n.bucket AND c.price = n.price
                  AND c.source_listing_id IS NULL)
            RETURNING 1)
        SELECT count(*) FROM ins
        """,
        makes, models, years, buckets, prices,
    )  # fmt: skip
    await conn.close()
    print(f"inserted {added} new comps ({len(rows) - added} already present)")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    asyncio.run(main(args[0] if args else "data/comps_craigslist.jsonl", "--dry-run" in sys.argv))
