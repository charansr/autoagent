"""user_preferences, alerts, failed_jobs

Revision ID: 0008_proactive_search
Revises: 0007_listing_url
Create Date: 2026-12-14

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0008_proactive_search"
down_revision: Union[str, None] = "0007_listing_url"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _id():
    return sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _user():
    return sa.Column(
        "user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )


def _created():
    return sa.Column(
        "created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "user_preferences",
        _id(),
        _user(),
        sa.Column("make", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("year_min", sa.Integer()),
        sa.Column("year_max", sa.Integer()),
        sa.Column("price_max", sa.Integer()),
        sa.Column("mileage_max", sa.Integer()),
        sa.Column("radius_miles", sa.Integer(), nullable=False, server_default="50"),
        sa.Column("min_deal_score", sa.Integer()),
        sa.Column("min_risk_score", sa.Integer()),
        # Craigslist has one site per metro area; without it only Cars.com can be searched.
        sa.Column("craigslist_site", sa.Text()),
        sa.Column("notify_email", sa.Boolean(), nullable=False, server_default=sa.true()),
        _created(),
    )
    op.create_index("ix_user_preferences_user", "user_preferences", ["user_id"])

    op.create_table(
        "alerts",
        _id(),
        _user(),
        sa.Column("listing_id", sa.UUID(), sa.ForeignKey("listings.id"), nullable=False),
        sa.Column(
            "preference_id",
            sa.UUID(),
            sa.ForeignKey("user_preferences.id", ondelete="SET NULL"),
        ),
        _created(),
        sa.Column("notified_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("opened_at", sa.TIMESTAMP(timezone=True)),
        # The idempotency guarantee: one alert per user per car, however often tasks rerun.
        sa.UniqueConstraint("user_id", "listing_id", name="uq_alerts_user_listing"),
    )
    op.create_index("ix_alerts_user_created", "alerts", ["user_id", sa.text("created_at DESC")])

    op.create_table(
        "failed_jobs",
        _id(),
        sa.Column("task", sa.Text(), nullable=False),
        sa.Column("args", JSONB()),
        sa.Column("error", sa.Text(), nullable=False),
        _created(),
    )

    # RLS: own rows only (the backend bypasses it, see 0002). failed_jobs gets no policy at all,
    # so only the backend can read it.
    for table in ("user_preferences", "alerts", "failed_jobs"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    for table in ("user_preferences", "alerts"):
        op.execute(
            f"CREATE POLICY {table}_select_own ON {table} FOR SELECT USING (auth.uid() = user_id)"
        )


def downgrade() -> None:
    op.drop_table("failed_jobs")
    op.drop_table("alerts")
    op.drop_table("user_preferences")
