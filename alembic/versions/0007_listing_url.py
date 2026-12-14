"""store the listing URL (only its hash was kept), so the dashboard and alerts can link back

Revision ID: 0007_listing_url
Revises: 0006_ci_ymm_indexes
"""

from alembic import op

revision = "0007_listing_url"
down_revision = "0006_ci_ymm_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE listings ADD COLUMN url text")  # nullable: old rows only have the hash


def downgrade() -> None:
    op.execute("ALTER TABLE listings DROP COLUMN url")
