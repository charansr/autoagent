import json
from dataclasses import dataclass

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

    def __post_init__(self):
        self.id = str(self.id)
        self.listing_id = str(self.listing_id)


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
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO scores
                    (listing_id, deal_score, risk_score, monthly_cost, score_components_json)
                VALUES ($1, $2, $3, $4, $5)
                RETURNING id, listing_id, deal_score, risk_score, monthly_cost, score_components_json
                """,
                listing_id,
                deal_score,
                risk_score,
                monthly_cost,
                json.dumps(score_components_json),
            )
        return ScoreRecord(
            id=str(row["id"]),
            listing_id=str(row["listing_id"]),
            deal_score=float(row["deal_score"]) if row["deal_score"] is not None else None,
            risk_score=float(row["risk_score"]) if row["risk_score"] is not None else None,
            monthly_cost=float(row["monthly_cost"]) if row["monthly_cost"] is not None else None,
            score_components_json=json.loads(row["score_components_json"])
            if row["score_components_json"]
            else None,
        )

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
                """
                SELECT id, listing_id, deal_score, risk_score, monthly_cost,
                       score_components_json, explain_json
                FROM scores
                WHERE listing_id = $1
                """,
                listing_id,
            )
        if row is None:
            return None
        return ScoreRecord(
            id=str(row["id"]),
            listing_id=str(row["listing_id"]),
            deal_score=float(row["deal_score"]) if row["deal_score"] is not None else None,
            risk_score=float(row["risk_score"]) if row["risk_score"] is not None else None,
            monthly_cost=float(row["monthly_cost"]) if row["monthly_cost"] is not None else None,
            score_components_json=json.loads(row["score_components_json"])
            if row["score_components_json"]
            else None,
            explain_json=json.loads(row["explain_json"]) if row["explain_json"] else None,
        )
