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
        # asyncpg returns uuid.UUID for uuid columns; the API contract is string.
        self.id = str(self.id)


class ListingRepository:
    """
    Owns ALL SQL that touches the listings table.
    Nothing outside this class writes SQL against listings.
    """

    def __init__(self, pool: asyncpg.Pool):
        # The pool is injected in — this class doesn't create it.
        # This is dependency injection: the caller decides which pool to use.
        self._pool = pool

    async def get_by_url_hash(self, url_hash: str) -> ListingRecord | None:
        """
        The cache-check step in your reactive pipeline.
        Returns None if this listing has never been seen before.
        """
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM listings WHERE url_hash = $1", url_hash)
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
        """
        Inserts a new listing. Returns the created record including
        the DB-generated id so the caller can reference it downstream.
        """
        url_hash = hashlib.sha256(url.encode()).hexdigest()
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO listings
                    (url_hash, platform, title, price, year, make, model, mileage, description, url)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                ON CONFLICT (url_hash) DO UPDATE SET
                    scraped_at = now(), url = EXCLUDED.url, title = EXCLUDED.title,
                    price = EXCLUDED.price, mileage = EXCLUDED.mileage,
                    description = EXCLUDED.description
                RETURNING *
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
            row = await conn.fetchrow("SELECT * FROM listings WHERE id = $1", listing_id)
        return ListingRecord(**dict(row)) if row else None
