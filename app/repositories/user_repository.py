from dataclasses import dataclass
from datetime import datetime
from typing import Optional
import asyncpg


@dataclass
class UserRecord:
    id: str
    email: str
    zip_code: Optional[str]
    age_bracket: Optional[str]
    monthly_mileage_est: Optional[int]
    api_calls_today: int
    api_calls_month: int
    created_at: datetime


class UserRepository:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def create(
        self,
        *,
        user_id: str,
        email: str,
        zip_code: Optional[str] = None,
        age_bracket: Optional[str] = None,
        monthly_mileage_est: Optional[int] = None,
    ) -> Optional[UserRecord]:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO users (id, email, zip_code, age_bracket, monthly_mileage_est)
                VALUES ($1, $2, $3, $4, $5)
                ON CONFLICT (email) DO NOTHING
                RETURNING *
                """,
                user_id, email, zip_code, age_bracket, monthly_mileage_est,
            )
        if row is None:
            return None
        return UserRecord(**dict(row))
    
    async def get_by_user_id(self, user_id: str) -> Optional[UserRecord]:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM users WHERE id = $1",
                user_id
            )
        if row is None:
            return None
        return UserRecord(**dict(row))
