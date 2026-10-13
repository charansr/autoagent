"""market_comps: one comp per source listing, backfilled from analysed listings

Revision ID: 0005_comps_from_listings
Revises: 0004_copilot_tables
Create Date: 2026-10-12

"""
from typing import Sequence, Union

from alembic import op

revision: str = "0005_comps_from_listings"
down_revision: Union[str, None] = "0004_copilot_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # PRD 7.1: every analysed listing becomes a comp for future queries. The unique index makes
    # that insert idempotent (ON CONFLICT) and is the only guard against double-counting.
    op.execute(
        "CREATE UNIQUE INDEX ux_market_comps_source_listing ON market_comps (source_listing_id) "
        "WHERE source_listing_id IS NOT NULL"
    )
    # Backfill: listings analysed before this migration. Insert only, nothing is rewritten.
    op.execute(
        """
        INSERT INTO market_comps (make, model, year, mileage_bucket, price, source_listing_id)
        SELECT make, model, year, (round(mileage / 10000.0) * 10000)::int, price, id
        FROM listings
        ON CONFLICT DO NOTHING
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM market_comps WHERE source_listing_id IS NOT NULL")
    op.execute("DROP INDEX ux_market_comps_source_listing")
