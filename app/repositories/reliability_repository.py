import asyncpg

from scoring.reliability import ReliabilitySignals

# v2: signals no longer come from NHTSA-complaint-only text (all negative by construction).
# Bumping this retires every older cached row without deleting anything.
SIGNALS_VERSION = 2
TTL_DAYS = 30  # corpus gets re-embedded now and then; don't serve signals forever


class ReliabilityRepository:
    """Owns all SQL against reliability_signals: LLM-extracted signals cached per make/model/year."""

    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def get(self, make: str, model: str, year: int) -> ReliabilitySignals | None:
        async with self._pool.acquire() as conn:
            raw = await conn.fetchval(
                """
                SELECT signals::text FROM reliability_signals
                WHERE make = $1 AND model = $2 AND year = $3
                  AND created_at > now() - make_interval(days => $4)
                """,
                f"{make.lower()}#v{SIGNALS_VERSION}",
                model.lower(),
                year,
                TTL_DAYS,
            )
        return ReliabilitySignals.model_validate_json(raw) if raw else None

    async def put(self, make: str, model: str, year: int, signals: ReliabilitySignals) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO reliability_signals (make, model, year, signals)
                VALUES ($1, $2, $3, $4::jsonb)
                ON CONFLICT (make, model, year)
                DO UPDATE SET signals = EXCLUDED.signals, created_at = now()
                """,
                f"{make.lower()}#v{SIGNALS_VERSION}",
                model.lower(),
                year,
                signals.model_dump_json(),
            )
