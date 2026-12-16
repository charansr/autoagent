"""Today's LLM spend. llm_usage in Postgres is the record; a counter (Redis) caches the running
total so the circuit breaker doesn't SUM the table on every request. Drop-in for UsageRepository."""

import logging
from datetime import UTC, datetime

logger = logging.getLogger(__name__)
TTL = 48 * 3600


def _key(day: datetime) -> str:
    return f"daily_spend:{day:%Y-%m-%d}"


class Budget:
    def __init__(self, usage, counters, clock=lambda: datetime.now(UTC)):
        self._usage, self._counters, self._clock = usage, counters, clock

    async def log(self, **row) -> None:
        await self._usage.log(**row)
        try:
            key = _key(self._clock())
            # Only add to a counter that exists: a missing one is rebuilt from the database,
            # which already includes this row.
            if await self._counters.get(key) is not None:
                total = await self._counters.incr(key, row["cost_usd"], TTL)
                if total == row["cost_usd"]:
                    # The key expired between get and incr, so incr recreated it holding only
                    # this call. Drop it; spend_since reseeds from the database (always safe).
                    await self._counters.delete(key)
        except Exception:
            logger.warning("spend counter unavailable; the database total still has this call")

    async def spend_since(self, start: datetime) -> float:
        """`start` is the beginning of the UTC day."""
        try:
            key = _key(start)
            total = await self._counters.get(key)
            if total is None:
                await self._counters.seed(key, await self._usage.spend_since(start), TTL)
                total = await self._counters.get(key)
            return total
        except Exception:
            logger.warning("spend counter unavailable; summing llm_usage instead")
            return await self._usage.spend_since(start)
