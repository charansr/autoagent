from datetime import datetime

import asyncpg


class UsageRepository:
    """Owns all SQL against llm_usage: one row per LLM call, read back by the circuit breaker."""

    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def log(
        self,
        *,
        user_id: str | None,
        endpoint: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        cost_usd: float,
    ) -> None:
        # user_id is looked up rather than passed straight in: a Supabase user who hasn't
        # onboarded has no users row, and the FK would drop the row (and its cost) entirely.
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO llm_usage
                    (user_id, endpoint, model, prompt_tokens, completion_tokens, cost_usd)
                VALUES ((SELECT id FROM users WHERE id = $1::uuid), $2, $3, $4, $5, $6)
                """,
                user_id,
                endpoint,
                model,
                prompt_tokens,
                completion_tokens,
                cost_usd,
            )

    async def spend_since(self, start: datetime) -> float:
        # Range scan on ix_llm_usage_created_at.
        async with self._pool.acquire() as conn:
            total = await conn.fetchval(
                "SELECT COALESCE(SUM(cost_usd), 0) FROM llm_usage WHERE created_at >= $1", start
            )
        return float(total)
