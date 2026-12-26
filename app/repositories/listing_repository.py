import hashlib
from dataclasses import dataclass

import asyncpg


@dataclass
class ListingRecord:
    id: str
    url_hash: str
    platform: str
    title: str
    price: float
    year: int
    make: str
    model: str
    mileage: int
    description: str
    seller_info: str | None
    status: str | None
    scraped_at: object | None
    url: str | None = None  # None for rows analysed before migration 0007

    def __post_init__(self):
        # asyncpg returns uuid.UUID and Decimal; the rest of the app works in str and float.
        self.id = str(self.id)
        self.price = float(self.price)


# Listed explicitly so that adding a column cannot break code that is already deployed.
COLUMNS = (
    "id, url_hash, platform, title, price, year, make, model, mileage, description, "
    "seller_info, status, scraped_at, url"
)


class ListingRepository:
    """Owns all SQL against the listings table."""

    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def get_by_url_hash(self, url_hash: str) -> ListingRecord | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                f"SELECT {COLUMNS} FROM listings WHERE url_hash = $1", url_hash
            )
        if row is None:
            return None
        return ListingRecord(**dict(row))

    async def create(
        self,
        platform: str,
        title: str,
        price: float,
        year: int,
        make: str,
        model: str,
        mileage: int,
        description: str,
        url: str,
    ) -> ListingRecord:
        """Insert a listing, or refresh the stored copy if the URL has been seen before."""
        url_hash = hashlib.sha256(url.encode()).hexdigest()
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                f"""
                INSERT INTO listings
                    (url_hash, platform, title, price, year, make, model, mileage, description, url)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                ON CONFLICT (url_hash) DO UPDATE SET
                    scraped_at = now(), url = EXCLUDED.url, title = EXCLUDED.title,
                    price = EXCLUDED.price, mileage = EXCLUDED.mileage,
                    description = EXCLUDED.description
                RETURNING {COLUMNS}
                """,
                url_hash,
                platform,
                title,
                price,
                year,
                make,
                model,
                mileage,
                description,
                url,
            )
        return ListingRecord(**dict(row))

    async def get_by_id(self, listing_id: str) -> ListingRecord | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(f"SELECT {COLUMNS} FROM listings WHERE id = $1", listing_id)
        return ListingRecord(**dict(row)) if row else None
