"""cache LLM-extracted reliability signals per make/model/year

Revision ID: 0003_reliability_signals
Revises: 0002_add_rls_policies
Create Date: 2026-10-11

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0003_reliability_signals"
down_revision: Union[str, None] = "0002_add_rls_policies"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Signals depend on the corpus, not the listing, so one row per YMM serves every listing.
    op.create_table(
        "reliability_signals",
        sa.Column("make", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("signals", JSONB(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("make", "model", "year"),
    )


def downgrade() -> None:
    op.drop_table("reliability_signals")
