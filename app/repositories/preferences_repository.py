from dataclasses import dataclass

import asyncpg


@dataclass
class Preference:
    id: str
    user_id: str
    make: str
    model: str
    year_min: int | None
    year_max: int | None
    price_max: int | None
    mileage_max: int | None
    radius_miles: int
    min_deal_score: int | None
    min_risk_score: int | None
    craigslist_site: str | None
    notify_email: bool
    zip_code: str | None = None  # from the user's profile

    def __post_init__(self):
        self.id, self.user_id = str(self.id), str(self.user_id)


FIELDS = (
    "make",
    "model",
    "year_min",
    "year_max",
    "price_max",
    "mileage_max",
    "radius_miles",
    "min_deal_score",
    "min_risk_score",
    "craigslist_site",
    "notify_email",
)
SELECT = f"""
    SELECT p.id, p.user_id, {", ".join("p." + f for f in FIELDS)}, u.zip_code
    FROM user_preferences p JOIN users u ON u.id = p.user_id
"""


class PreferencesRepository:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def create(self, user_id: str, values: dict, limit: int) -> Preference | None:
        """None when the user already has `limit` searches. A per-user advisory lock serialises
        the count and insert, so two quick clicks can't both slip under the limit."""
        placeholders = ", ".join(f"${i}" for i in range(2, len(FIELDS) + 2))
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock(hashtext($1))", user_id)
            new_id = await conn.fetchval(
                f"""
                INSERT INTO user_preferences (user_id, {", ".join(FIELDS)})
                SELECT $1::uuid, {placeholders}
                WHERE (SELECT count(*) FROM user_preferences WHERE user_id = $1::uuid)
                      < ${len(FIELDS) + 2}::int
                RETURNING id
                """,
                user_id,
                *(values[f] for f in FIELDS),
                limit,
            )
        if new_id is None:
            return None
        return Preference(**await self._pool.fetchrow(f"{SELECT} WHERE p.id = $1", new_id))

    async def list_for_user(self, user_id: str) -> list[Preference]:
        rows = await self._pool.fetch(
            f"{SELECT} WHERE p.user_id = $1::uuid ORDER BY p.created_at", user_id
        )
        return [Preference(**r) for r in rows]

    async def delete(self, user_id: str, preference_id: str) -> bool:
        return (
            await self._pool.fetchval(
                "DELETE FROM user_preferences WHERE id = $1::uuid AND user_id = $2::uuid "
                "RETURNING id",
                preference_id,
                user_id,
            )
            is not None
        )

    async def active(self, ids: list[str] | None = None) -> list[Preference]:
        rows = await self._pool.fetch(
            f"{SELECT} WHERE $1::uuid[] IS NULL OR p.id = ANY($1::uuid[]) ORDER BY p.created_at",
            ids,
        )
        return [Preference(**r) for r in rows]
