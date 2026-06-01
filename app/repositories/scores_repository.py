import json
from dataclasses import dataclass
from typing import Optional
import asyncpg


@dataclass
class ScoreRecord:
    id: str
    listing_id: str
    deal_score: Optional[float]
    risk_score: Optional[float]
    monthly_cost: Optional[float]
    score_components_json: Optional[dict]


class ScoresRepository:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def create(
        self,
        listing_id: str,
        deal_score: Optional[float],
        risk_score: Optional[float],
        monthly_cost: Optional[float],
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
            score_components_json=json.loads(row["score_components_json"]) if row["score_components_json"] else None,
        )

    async def get_by_listing_id(self, listing_id: str) -> Optional[ScoreRecord]:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, listing_id, deal_score, risk_score, monthly_cost, score_components_json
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
            score_components_json=json.loads(row["score_components_json"]) if row["score_components_json"] else None,
        )
