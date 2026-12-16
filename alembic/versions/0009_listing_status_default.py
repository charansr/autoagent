"""listings.status default was the text "'active'" (quote characters included)

431a979cc62b passed server_default="'active'", which SQLAlchemy emitted verbatim as a quoted
literal inside a quoted literal. Only the default changes; existing rows are not rewritten.

Revision ID: 0009_listing_status_default
Revises: 0008_proactive_search
"""

from alembic import op

revision = "0009_listing_status_default"
down_revision = "0008_proactive_search"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE listings ALTER COLUMN status SET DEFAULT 'active'")


def downgrade() -> None:
    op.execute("""ALTER TABLE listings ALTER COLUMN status SET DEFAULT '''active'''""")
