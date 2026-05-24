"""create v1 table

Revision ID: 431a979cc62b
Revises: 
Create Date: 2026-05-24 14:56:25.089591

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '431a979cc62b'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector;")
    op.create_table(
        "listings"
    )


def downgrade() -> None:
    pass
