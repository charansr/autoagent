from dataclasses import dataclass
from datetime import datetime

import asyncpg


@dataclass
class UserRecord:
    id: str
    email: str
    zip_code: str | None
    age_bracket: str | None
    monthly_mileage_est: int | None
    api_calls_today: int
    api_calls_month: int
    created_at: datetime


COLUMNS = (
    "id, email, zip_code, age_bracket, monthly_mileage_est, "
    "api_calls_today, api_calls_month, created_at"
)


class EmailTaken(Exception):
    """The email already belongs to a different account."""


class UserRepository:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def create(
        self,
        *,
        user_id: str,
        email: str,
        zip_code: str | None = None,
        age_bracket: str | None = None,
        monthly_mileage_est: int | None = None,
    ) -> UserRecord | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                f"""
                INSERT INTO users (id, email, zip_code, age_bracket, monthly_mileage_est)
                VALUES ($1, $2, $3, $4, $5)
                ON CONFLICT DO NOTHING
                RETURNING {COLUMNS}
                """,
                user_id,
                email,
                zip_code,
                age_bracket,
                monthly_mileage_est,
            )
        if row is None:
            return None
        return UserRecord(**{**dict(row), "id": str(row["id"])})

    async def get_by_user_id(self, user_id: str) -> UserRecord | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(f"SELECT {COLUMNS} FROM users WHERE id = $1", user_id)
        if row is None:
            return None
        return UserRecord(**{**dict(row), "id": str(row["id"])})

    async def upsert(
        self,
        *,
        user_id: str,
        email: str,
        zip_code: str | None,
        age_bracket: str | None,
        monthly_mileage_est: int | None,
    ) -> UserRecord:
        async with self._pool.acquire() as conn:
            try:
                row = await conn.fetchrow(
                    f"""
                    INSERT INTO users (id, email, zip_code, age_bracket, monthly_mileage_est)
                    VALUES ($1::uuid, $2, $3, $4, $5)
                    ON CONFLICT (id) DO UPDATE SET
                        zip_code = EXCLUDED.zip_code,
                        age_bracket = EXCLUDED.age_bracket,
                        monthly_mileage_est = EXCLUDED.monthly_mileage_est
                    RETURNING {COLUMNS}
                    """,
                    user_id,
                    email,
                    zip_code,
                    age_bracket,
                    monthly_mileage_est,
                )
            except asyncpg.UniqueViolationError:
                raise EmailTaken from None
        return UserRecord(**{**dict(row), "id": str(row["id"])})
