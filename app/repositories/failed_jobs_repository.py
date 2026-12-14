import json

import asyncpg


class FailedJobsRepository:
    """Dead-letter table: tasks that used up their retries, kept for inspection."""

    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def record(self, task: str, args: list, error: str) -> None:
        await self._pool.execute(
            "INSERT INTO failed_jobs (task, args, error) VALUES ($1, $2, $3)",
            task,
            json.dumps(args, default=str),
            error[:2000],
        )
