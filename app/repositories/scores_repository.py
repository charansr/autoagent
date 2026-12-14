import json
from dataclasses import dataclass
from datetime import datetime

import asyncpg


@dataclass
class ScoreRecord:
    id: str
    listing_id: str
    deal_score: float | None
    risk_score: float | None
    monthly_cost: float | None
    score_components_json: dict | None
    explain_json: dict | None = None
    scored_at: datetime | None = None

    def __post_init__(self):
        self.id = str(self.id)
        self.listing_id = str(self.listing_id)


COLUMNS = (
    "id, listing_id, deal_score, risk_score, monthly_cost, "
    "score_components_json, explain_json, scored_at"
)


def _record(row) -> ScoreRecord:
    number = lambda v: float(v) if v is not None else None  # noqa: E731
    return ScoreRecord(
        id=row["id"],
        listing_id=row["listing_id"],
        deal_score=number(row["deal_score"]),
        risk_score=number(row["risk_score"]),
        monthly_cost=number(row["monthly_cost"]),
        score_components_json=json.loads(row["score_components_json"])
        if row["score_components_json"]
        else None,
        explain_json=json.loads(row["explain_json"]) if row["explain_json"] else None,
        scored_at=row["scored_at"],
    )


class ScoresRepository:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def create(
        self,
        listing_id: str,
        deal_score: float | None,
        risk_score: float | None,
        monthly_cost: float | None,
        score_components_json: dict,
    ) -> ScoreRecord:
        """Insert, or replace a stale scorecard (its explanation described the old numbers)."""
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                f"""
                INSERT INTO scores
                    (listing_id, deal_score, risk_score, monthly_cost, score_components_json)
                VALUES ($1, $2, $3, $4, $5)
                ON CONFLICT (listing_id) DO UPDATE SET
                    deal_score = EXCLUDED.deal_score,
                    risk_score = EXCLUDED.risk_score,
                    monthly_cost = EXCLUDED.monthly_cost,
                    score_components_json = EXCLUDED.score_components_json,
                    explain_json = NULL,
                    scored_at = now()
                RETURNING {COLUMNS}
                """,
                listing_id,
                deal_score,
                risk_score,
                monthly_cost,
                json.dumps(score_components_json),
            )
        return _record(row)

    async def update_explain_json(self, listing_id: str, explain_json: dict) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(
                "UPDATE scores SET explain_json = $1 WHERE listing_id = $2",
                json.dumps(explain_json),
                listing_id,
            )

    async def get_by_listing_id(self, listing_id: str) -> ScoreRecord | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                f"SELECT {COLUMNS} FROM scores WHERE listing_id = $1", listing_id
            )
        return _record(row) if row else None
