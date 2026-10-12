import asyncpg


class FeedbackRepository:
    """Owns all SQL against feedback: thumbs up/down on a copilot turn."""

    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def upsert(
        self, user_id: str, listing_id: str, turn_id: str, rating: int, comment: str | None
    ) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO feedback (user_id, listing_id, copilot_turn_id, rating, comment)
                VALUES ($1::uuid, $2::uuid, $3::uuid, $4, $5)
                ON CONFLICT (user_id, copilot_turn_id)
                DO UPDATE SET rating = EXCLUDED.rating, comment = EXCLUDED.comment
                """,
                user_id,
                listing_id,
                turn_id,
                rating,
                comment,
            )
