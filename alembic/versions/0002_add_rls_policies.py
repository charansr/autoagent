"""add rls policies

Revision ID: 0002_add_rls_policies
Revises: 431a979cc62b
Create Date: 2026-05-27

"""
from typing import Sequence, Union
from alembic import op

revision: str = '0002_add_rls_policies'
down_revision: Union[str, None] = '431a979cc62b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:

    # ------------------------------------------------------------------
    # WHAT IS RLS?
    # Row Level Security is a Postgres feature that attaches a WHERE
    # clause to every query on a table — automatically, at the database
    # level. A user querying SELECT * FROM users only gets back their
    # own row, even if the application code forgets to filter.
    #
    # HOW SUPABASE WIRES IT UP:
    # When a request arrives via the Supabase REST API or a client using
    # a user JWT, Supabase sets a Postgres session variable:
    #   request.jwt.claims -> { "sub": "<user UUID>", ... }
    # The auth.uid() function reads that variable and returns the UUID.
    # RLS policies compare auth.uid() against a column to decide which
    # rows are visible.
    #
    # WHAT ABOUT FASTAPI + ASYNCPG?
    # FastAPI connects directly to Postgres as the postgres superuser
    # (via DATABASE_URL). Superusers BYPASS RLS entirely. This means
    # all backend operations work without restriction.
    # RLS protects against:
    #   - Direct access via the Supabase dashboard
    #   - Future frontend code using supabase-js directly
    #   - Any client using the anon or user JWT with the REST API
    # ------------------------------------------------------------------


    # ==================== users table ====================
    # The users table is the most sensitive — it contains email,
    # zip code, age bracket. A user should only see their own row.
    #
    # ENABLE ROW LEVEL SECURITY:
    # This turns RLS on for the table. Once enabled, any connection
    # that is NOT a superuser sees zero rows by default — until a
    # policy explicitly grants access. This is the "default deny" model.
    op.execute("ALTER TABLE users ENABLE ROW LEVEL SECURITY")

    # SELECT policy — auth.uid() = id
    # USING clause: applied to SELECT, UPDATE, DELETE.
    # auth.uid() returns the UUID from the JWT's 'sub' claim.
    # users.id is the Supabase Auth UUID (we fixed this in onboard.py).
    # Result: a user can only SELECT the row where their UUID is the PK.
    op.execute("""
        CREATE POLICY users_select_own ON users
        FOR SELECT
        USING (auth.uid() = id)
    """)

    # INSERT policy — WITH CHECK clause
    # WITH CHECK: applied to INSERT and UPDATE. Validates the NEW row
    # being written, not the existing rows.
    # This ensures a user can only insert a row where id = their own
    # auth UUID — preventing someone from creating a row impersonating
    # another user. The onboard endpoint already enforces this in code,
    # but defense in depth means the DB enforces it too.
    op.execute("""
        CREATE POLICY users_insert_own ON users
        FOR INSERT
        WITH CHECK (auth.uid() = id)
    """)

    # UPDATE policy — USING + WITH CHECK
    # USING: which existing rows can be targeted for update.
    # WITH CHECK: what the row must look like after the update.
    # Together: you can only update your own row, and you cannot
    # change your id to someone else's UUID.
    op.execute("""
        CREATE POLICY users_update_own ON users
        FOR UPDATE
        USING (auth.uid() = id)
        WITH CHECK (auth.uid() = id)
    """)


    # ==================== llm_usage table ====================
    # llm_usage tracks per-call LLM costs. Each row has a user_id FK
    # to users.id. A user should only be able to read their own usage.
    # The backend (superuser) still inserts rows freely — RLS is bypassed
    # for superuser connections.
    op.execute("ALTER TABLE llm_usage ENABLE ROW LEVEL SECURITY")

    # SELECT only — users can view their own usage records.
    # No INSERT/UPDATE policy needed here: only the backend inserts
    # into llm_usage (via asyncpg superuser connection), never the client.
    op.execute("""
        CREATE POLICY llm_usage_select_own ON llm_usage
        FOR SELECT
        USING (auth.uid() = user_id)
    """)


    # ==================== Public read-only tables ====================
    # These tables have no user_id column — they're shared data used
    # by the scoring engine. Any authenticated user should be able to
    # read them. No INSERT/UPDATE/DELETE policies — only the backend
    # (superuser) writes to these tables.
    #
    # auth.role() returns the role from the JWT:
    # 'authenticated' = logged-in user, 'anon' = unauthenticated.
    # We only allow authenticated users to read these tables.

    for table in ("listings", "scores", "market_comps", "vehicles",
                  "vin_reports", "embeddings"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""
            CREATE POLICY {table}_select_authenticated ON {table}
            FOR SELECT
            USING (auth.role() = 'authenticated')
        """)

    # eval_cases: internal only — no client should ever read this directly.
    # Enabling RLS with no policies = default deny for all non-superusers.
    op.execute("ALTER TABLE eval_cases ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    # Drop policies before disabling RLS.
    # Disabling RLS does not automatically drop policies — they persist
    # and would re-apply if RLS were re-enabled.

    op.execute("ALTER TABLE eval_cases DISABLE ROW LEVEL SECURITY")

    for table in ("listings", "scores", "market_comps", "vehicles",
                  "vin_reports", "embeddings"):
        op.execute(f"DROP POLICY IF EXISTS {table}_select_authenticated ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    op.execute("DROP POLICY IF EXISTS llm_usage_select_own ON llm_usage")
    op.execute("ALTER TABLE llm_usage DISABLE ROW LEVEL SECURITY")

    op.execute("DROP POLICY IF EXISTS users_update_own ON users")
    op.execute("DROP POLICY IF EXISTS users_insert_own ON users")
    op.execute("DROP POLICY IF EXISTS users_select_own ON users")
    op.execute("ALTER TABLE users DISABLE ROW LEVEL SECURITY")
