import json
from datetime import datetime, timedelta

import asyncpg


class CopilotRepository:
    """Owns all SQL against copilot_turns: one row per chat message."""

    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def add_turn(
        self,
        *,
        user_id: str,
        listing_id: str,
        session_id: str,
        role: str,
        content: str,
        tool_calls: list | None = None,
        model: str | None = None,
    ) -> str:
        async with self._pool.acquire() as conn:
            turn_id = await conn.fetchval(
                """
                INSERT INTO copilot_turns
                    (user_id, listing_id, session_id, role, content, tool_calls_json, model)
                VALUES ($1::uuid, $2::uuid, $3::uuid, $4, $5, $6::jsonb, $7)
                RETURNING id
                """,
                user_id,
                listing_id,
                session_id,
                role,
                content,
                json.dumps(tool_calls) if tool_calls is not None else None,
                model,
            )
        return str(turn_id)

    async def history(self, user_id: str, session_id: str, limit: int = 10) -> list[dict]:
        """Last `limit` messages of a session, oldest first (user_id scopes it to the caller)."""
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT role, content FROM (
                    SELECT role, content, created_at FROM copilot_turns
                    WHERE user_id = $1::uuid AND session_id = $2::uuid
                    ORDER BY created_at DESC LIMIT $3
                ) t ORDER BY created_at
                """,
                user_id,
                session_id,
                limit,
            )
        return [{"role": r["role"], "content": r["content"]} for r in rows]

    async def get_listing_id(self, user_id: str, turn_id: str) -> str | None:
        """The listing a turn belongs to, only if the caller owns the turn."""
        async with self._pool.acquire() as conn:
            row = await conn.fetchval(
                "SELECT listing_id FROM copilot_turns WHERE id = $1::uuid AND user_id = $2::uuid",
                turn_id,
                user_id,
            )
        return str(row) if row else None

    async def user_message_window(
        self, user_id: str, window: timedelta
    ) -> tuple[int, datetime | None]:
        """How many messages the user sent in the last `window`, and when the oldest of them was
        sent (it leaves the window first, so it gives the rate limiter's reset time). Counting
        copilot_turns avoids a second counter store (rule 11); served by the user_id index."""
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT count(*) AS n, min(created_at) AS oldest FROM copilot_turns "
                "WHERE user_id = $1::uuid AND role = 'user' AND created_at > now() - $2::interval",
                user_id,
                window,
            )
        return row["n"], row["oldest"]
