from dataclasses import dataclass
from datetime import datetime

import asyncpg


@dataclass
class Alert:
    """An alert joined with what the dashboard and the email need to show."""

    id: str
    listing_id: str
    title: str
    price: float
    url: str | None
    deal_score: float | None
    risk_score: float | None
    monthly_cost: float | None
    created_at: datetime
    opened_at: datetime | None
    email: str

    def __post_init__(self):
        self.id, self.listing_id = str(self.id), str(self.listing_id)
        for name in ("price", "deal_score", "risk_score", "monthly_cost"):
            if (value := getattr(self, name)) is not None:
                setattr(self, name, float(value))


SELECT = """
    SELECT a.id, a.listing_id, l.title, l.price, l.url, s.deal_score, s.risk_score,
           s.monthly_cost, a.created_at, a.opened_at, u.email
    FROM alerts a
    JOIN listings l ON l.id = a.listing_id
    JOIN users u ON u.id = a.user_id
    LEFT JOIN scores s ON s.listing_id = a.listing_id
"""


class AlertsRepository:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def create(self, user_id: str, listing_id: str, preference_id: str) -> str | None:
        """One alert per user per car. Returns its id while it has not been emailed, so a
        retried task can still send it, and None afterwards."""
        row = await self._pool.fetchrow(
            """
            INSERT INTO alerts (user_id, listing_id, preference_id)
            VALUES ($1::uuid, $2::uuid, $3::uuid)
            ON CONFLICT (user_id, listing_id) DO UPDATE SET listing_id = EXCLUDED.listing_id
            RETURNING id, notified_at
            """,
            user_id,
            listing_id,
            preference_id,
        )
        return None if row["notified_at"] else str(row["id"])

    async def claim(self, alert_id: str) -> Alert | None:
        """Mark as notified *before* sending, atomically, so two workers can't both email it."""
        claimed = await self._pool.fetchval(
            "UPDATE alerts SET notified_at = now() WHERE id = $1::uuid AND notified_at IS NULL "
            "RETURNING id",
            alert_id,
        )
        if claimed is None:
            return None
        return Alert(**await self._pool.fetchrow(f"{SELECT} WHERE a.id = $1", claimed))

    async def release(self, alert_id: str) -> None:
        await self._pool.execute(
            "UPDATE alerts SET notified_at = NULL WHERE id = $1::uuid", alert_id
        )

    async def list_for_user(self, user_id: str, limit: int = 50) -> list[Alert]:
        rows = await self._pool.fetch(
            f"{SELECT} WHERE a.user_id = $1::uuid ORDER BY a.created_at DESC LIMIT $2",
            user_id,
            limit,
        )
        return [Alert(**r) for r in rows]

    async def mark_opened(self, user_id: str, alert_id: str) -> bool:
        return (
            await self._pool.fetchval(
                "UPDATE alerts SET opened_at = COALESCE(opened_at, now()) "
                "WHERE id = $1::uuid AND user_id = $2::uuid RETURNING id",
                alert_id,
                user_id,
            )
            is not None
        )
