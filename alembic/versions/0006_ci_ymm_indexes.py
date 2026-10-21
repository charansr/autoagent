"""case-insensitive make/model indexes for comps and embeddings

Revision ID: 0006_ci_ymm_indexes
Revises: 0005_comps_from_listings
Create Date: 2026-10-21

"""
from typing import Sequence, Union

from alembic import op

revision: str = "0006_ci_ymm_indexes"
down_revision: Union[str, None] = "0005_comps_from_listings"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # The scraper writes "4RUNNER" where the corpus has "4Runner"; lookups now compare lower()
    # on both sides, and these expression indexes keep them index-served. Additive only.
    op.execute("CREATE INDEX ix_market_comps_ymm_ci ON market_comps (lower(make), lower(model), year)")
    op.execute("CREATE INDEX ix_embeddings_make_model_ci ON embeddings (lower(make), lower(model))")


def downgrade() -> None:
    op.execute("DROP INDEX ix_embeddings_make_model_ci")
    op.execute("DROP INDEX ix_market_comps_ymm_ci")
