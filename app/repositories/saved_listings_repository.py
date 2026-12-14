from datetime import datetime

import asyncpg


class SavedListingsRepository:
    """Owns all SQL against saved_listings (the dashboard's source)."""

    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def save(self, user_id: str, listing_id: str) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO saved_listings (user_id, listing_id) VALUES ($1::uuid, $2::uuid) "
                "ON CONFLICT DO NOTHING",
                user_id,
                listing_id,
            )

    async def unsave(self, user_id: str, listing_id: str) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM saved_listings WHERE user_id = $1::uuid AND listing_id = $2::uuid",
                user_id,
                listing_id,
            )

    async def exists(self, user_id: str, listing_id: str) -> bool:
        async with self._pool.acquire() as conn:
            return await conn.fetchval(
                "SELECT EXISTS (SELECT 1 FROM saved_listings "
                "WHERE user_id = $1::uuid AND listing_id = $2::uuid)",
                user_id,
                listing_id,
            )

    async def page(
        self, user_id: str, limit: int, after: tuple[datetime, str] | None
    ) -> list[dict]:
        """Newest first, keyset-paginated on (created_at, listing_id): stable under inserts and
        O(limit) however deep the page, unlike OFFSET. Served by ix_saved_listings_user_created."""
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT s.created_at AS saved_at, l.id, l.platform, l.title, l.price, l.year,
                       l.make, l.model, l.mileage, l.url,
                       sc.deal_score, sc.risk_score, sc.monthly_cost
                FROM saved_listings s
                JOIN listings l ON l.id = s.listing_id
                LEFT JOIN scores sc ON sc.listing_id = l.id
                WHERE s.user_id = $1::uuid
                  AND ($2::timestamptz IS NULL OR (s.created_at, s.listing_id) < ($2, $3::uuid))
                ORDER BY s.created_at DESC, s.listing_id DESC
                LIMIT $4
                """,
                user_id,
                after[0] if after else None,
                after[1] if after else None,
                limit,
            )
        return [dict(r) for r in rows]
