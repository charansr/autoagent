"""copilot_turns, feedback, saved_listings

Revision ID: 0004_copilot_tables
Revises: 0003_reliability_signals
Create Date: 2026-10-12

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0004_copilot_tables"
down_revision: Union[str, None] = "0003_reliability_signals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID_PK = dict(primary_key=True, server_default=sa.text("gen_random_uuid()"))
NOW = dict(server_default=sa.text("now()"), nullable=False)


def upgrade() -> None:
    # One row per message (user or assistant). session_id groups a conversation about one listing.
    op.create_table(
        "copilot_turns",
        sa.Column("id", sa.UUID(), **UUID_PK),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("listing_id", sa.UUID(), sa.ForeignKey("listings.id"), nullable=False),
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("tool_calls_json", JSONB(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), **NOW),
        sa.CheckConstraint("role IN ('user', 'assistant')", name="ck_copilot_turns_role"),
    )
    # History load: "this user's session, oldest first".
    op.create_index("ix_copilot_turns_session", "copilot_turns", ["user_id", "session_id", "created_at"])

    op.create_table(
        "feedback",
        sa.Column("id", sa.UUID(), **UUID_PK),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("listing_id", sa.UUID(), sa.ForeignKey("listings.id"), nullable=False),
        sa.Column("copilot_turn_id", sa.UUID(), sa.ForeignKey("copilot_turns.id"), nullable=False),
        sa.Column("rating", sa.SmallInteger(), nullable=False),  # +1 thumbs up, -1 thumbs down
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), **NOW),
        sa.CheckConstraint("rating IN (-1, 1)", name="ck_feedback_rating"),
        # One vote per user per turn; re-voting upserts.
        sa.UniqueConstraint("user_id", "copilot_turn_id", name="uq_feedback_user_turn"),
    )

    op.create_table(
        "saved_listings",
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("listing_id", sa.UUID(), sa.ForeignKey("listings.id"), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), **NOW),
        sa.PrimaryKeyConstraint("user_id", "listing_id"),
    )
    # Dashboard keyset pagination: newest first per user.
    op.create_index("ix_saved_listings_user_created", "saved_listings", ["user_id", sa.text("created_at DESC"), "listing_id"])

    # RLS: own rows only. The backend connects as superuser and bypasses these (see 0002).
    for table in ("copilot_turns", "feedback", "saved_listings"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_select_own ON {table} FOR SELECT USING (auth.uid() = user_id)")
        op.execute(f"CREATE POLICY {table}_insert_own ON {table} FOR INSERT WITH CHECK (auth.uid() = user_id)")
    op.execute("CREATE POLICY saved_listings_delete_own ON saved_listings FOR DELETE USING (auth.uid() = user_id)")


def downgrade() -> None:
    # Dropping a table drops its RLS policies and indexes with it.
    op.drop_table("saved_listings")
    op.drop_table("feedback")
    op.drop_table("copilot_turns")
