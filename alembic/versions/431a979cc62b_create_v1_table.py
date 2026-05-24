"""create v1 table

Revision ID: 431a979cc62b
Revises: 
Create Date: 2026-05-24 14:56:25.089591

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, TEXT, ARRAY



# revision identifiers, used by Alembic.
revision: str = '431a979cc62b'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Enable the pgvector extension first — must happen before any
    # vector column is created. IF NOT EXISTS makes this idempotent
    # (safe to run twice without error).
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # ------------------------------------------------------------------
    # users
    # Must be created before any table that references user_id,
    # because foreign keys must point to existing tables.
    # ------------------------------------------------------------------
    op.create_table(
        "users",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("email", sa.Text(), nullable=False, unique=True),
        sa.Column("zip_code", sa.Text()),
        sa.Column("age_bracket", sa.Text()),
        sa.Column("monthly_mileage_est", sa.Integer()),
        sa.Column("api_calls_today", sa.Integer(), server_default="0", nullable=False),
        sa.Column("api_calls_month", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
    )

    # ------------------------------------------------------------------
    # listings
    # Deduplication anchor — url_hash is the unique key used to check
    # whether we've already seen this listing URL (cache lookup in step 4
    # of the reactive pipeline). index=True on url_hash makes that lookup O(log n).
    # ------------------------------------------------------------------
    op.create_table(
        "listings",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("url_hash", sa.Text(), nullable=False, unique=True),
        sa.Column("platform", sa.Text(), nullable=False),        # 'craigslist' | 'cars_com'
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("price", sa.Numeric(10, 2)),
        sa.Column("year", sa.Integer()),
        sa.Column("make", sa.Text()),
        sa.Column("model", sa.Text()),
        sa.Column("mileage", sa.Integer()),
        sa.Column("description", sa.Text()),
        sa.Column("seller_info", JSONB),                         # flexible blob: name, type, contact
        sa.Column("scraped_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("status", sa.Text(), server_default="'active'"),  # active | expired | sold
    )
    op.create_index("ix_listings_url_hash", "listings", ["url_hash"])

    # ------------------------------------------------------------------
    # vehicles
    # Keyed by VIN (or pseudo-VIN for listings without one).
    # specs_json holds everything NHTSA returns that doesn't need its
    # own column — trim details, body class, plant country, etc.
    # ------------------------------------------------------------------
    op.create_table(
        "vehicles",
        sa.Column("vin", sa.Text(), primary_key=True),
        sa.Column("year", sa.Integer()),
        sa.Column("make", sa.Text()),
        sa.Column("model", sa.Text()),
        sa.Column("trim", sa.Text()),
        sa.Column("engine", sa.Text()),
        sa.Column("transmission", sa.Text()),
        sa.Column("specs_json", JSONB),
        sa.Column("decoded_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
    )

    # ------------------------------------------------------------------
    # vin_reports
    # Cached NHTSA enrichment per VIN. 7-day TTL is enforced in
    # application code (not the DB) by checking enriched_at.
    # Separate from vehicles so a VIN can be decoded without
    # fetching complaints/recalls yet.
    # ------------------------------------------------------------------
    op.create_table(
        "vin_reports",
        sa.Column("vin", sa.Text(), primary_key=True),
        sa.Column("recalls_json", JSONB),
        sa.Column("complaints_json", JSONB),
        sa.Column("complaint_count", sa.Integer(), server_default="0"),
        sa.Column("recall_count", sa.Integer(), server_default="0"),
        sa.Column("enriched_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
    )

    # ------------------------------------------------------------------
    # scores
    # One row per listing. score_components_json stores the raw weighted
    # sub-scores so the explain endpoint can reference them without
    # re-running the scoring engine. explain_json is the cached LLM
    # narrative so we never pay for the same explanation twice.
    # ------------------------------------------------------------------
    op.create_table(
        "scores",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("listing_id", sa.UUID(), sa.ForeignKey("listings.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("deal_score", sa.Numeric(5, 2)),
        sa.Column("risk_score", sa.Numeric(5, 2)),
        sa.Column("monthly_cost", sa.Numeric(10, 2)),
        sa.Column("score_components_json", JSONB),
        sa.Column("explain_json", JSONB),
        sa.Column("model_used", sa.Text()),                      # e.g. 'gpt-4o-mini'
        sa.Column("scored_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_scores_listing_id", "scores", ["listing_id"])

    # ------------------------------------------------------------------
    # market_comps
    # Self-built pricing dataset. Every listing we scrape also feeds
    # this table so Deal Score gets better over time.
    # Composite index on (make, model, year, mileage_bucket, geo_hash)
    # is the exact query pattern used when computing Deal Score —
    # "find all comps for this YMM within this geo and mileage range."
    # ------------------------------------------------------------------
    op.create_table(
        "market_comps",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("make", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("mileage_bucket", sa.Integer()),               # e.g. 50000 (rounded to nearest 10k)
        sa.Column("geo_hash", sa.Text()),                        # geohash of listing location
        sa.Column("price", sa.Numeric(10, 2), nullable=False),
        sa.Column("source_listing_id", sa.UUID(), sa.ForeignKey("listings.id", ondelete="SET NULL")),
        sa.Column("scraped_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index(
        "ix_market_comps_ymm_geo",
        "market_comps",
        ["make", "model", "year", "mileage_bucket", "geo_hash"],
    )

    # ------------------------------------------------------------------
    # embeddings
    # The pgvector RAG corpus. Each row is one ~300-token chunk of text
    # (Reddit post, NHTSA complaint narrative, etc.) plus its embedding.
    # The metadata columns (make, model, year_min, year_max) enable
    # pre-filtering BEFORE vector similarity search — this is the key
    # design choice that prevents cross-model contamination.
    # ------------------------------------------------------------------
    op.create_table(
        "embeddings",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("content", sa.Text(), nullable=False),
        # vector(1536) is a pgvector type — 1536 dims matches
        # text-embedding-3-small output size
        sa.Column("embedding", sa.Text()),                       # typed as Text here; pgvector handles it via the extension
        sa.Column("source", sa.Text()),                          # 'reddit' | 'nhtsa_complaint'
        sa.Column("make", sa.Text()),
        sa.Column("model", sa.Text()),
        sa.Column("year_min", sa.Integer()),
        sa.Column("year_max", sa.Integer()),
        sa.Column("tags", ARRAY(TEXT)),
        sa.Column("indexed_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    # Partial index on metadata columns used in WHERE clause before vector search
    op.create_index("ix_embeddings_make_model", "embeddings", ["make", "model"])

    # Alter the embedding column to the actual pgvector type after table creation.
    # We can't express vector(1536) through SQLAlchemy's type system without
    # the pgvector SQLAlchemy extension, so we do it with raw SQL.
    op.execute("ALTER TABLE embeddings ALTER COLUMN embedding TYPE vector(1536) USING embedding::vector(1536)")

    # HNSW index for fast approximate nearest-neighbor search.
    # HNSW (Hierarchical Navigable Small World) is the pgvector index type
    # that gives you fast similarity search at the cost of some memory.
    # ops = vector_cosine_ops means we're using cosine similarity (standard for text embeddings).
    op.execute("""
        CREATE INDEX ix_embeddings_hnsw
        ON embeddings
        USING hnsw (embedding vector_cosine_ops)
    """)

    # ------------------------------------------------------------------
    # eval_cases
    # Golden set for regression testing. Each row is a known listing
    # snapshot with human-annotated expected score ranges. The pytest
    # CI suite runs the scoring engine against these and fails if
    # outputs fall outside expected ranges.
    # ------------------------------------------------------------------
    op.create_table(
        "eval_cases",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("listing_snapshot_json", JSONB, nullable=False),
        sa.Column("expected_deal_score_range", JSONB),           # e.g. [55, 75]
        sa.Column("expected_risk_score_range", JSONB),
        sa.Column("expected_cost_range", JSONB),
        sa.Column("expected_top_risk_factors", JSONB),           # e.g. ["nhtsa_complaints", "rag_reliability"]
        sa.Column("notes", sa.Text()),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
    )

    # ------------------------------------------------------------------
    # llm_usage
    # Per-call cost tracking. The circuit breaker reads this table
    # (via a Redis counter incremented here) to halt LLM calls when
    # daily spend exceeds $5. user_id is nullable because unauthenticated
    # requests (e.g. extension before login) still incur cost.
    # ------------------------------------------------------------------
    op.create_table(
        "llm_usage",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("endpoint", sa.Text()),                        # '/api/v1/analyze'
        sa.Column("model", sa.Text()),                           # 'gpt-4o-mini'
        sa.Column("prompt_tokens", sa.Integer()),
        sa.Column("completion_tokens", sa.Integer()),
        sa.Column("cost_usd", sa.Numeric(10, 6)),                # 6 decimal places — costs are tiny
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_llm_usage_created_at", "llm_usage", ["created_at"])

    

def downgrade() -> None:
    # Drop in reverse order of creation.
    # Tables with foreign keys must be dropped BEFORE the tables they reference.
    # If you drop 'listings' before 'scores', Postgres will error because
    # scores.listing_id still points to listings.id.
    op.drop_table("llm_usage")
    op.drop_table("eval_cases")
    op.drop_index("ix_embeddings_hnsw", table_name="embeddings")
    op.drop_index("ix_embeddings_make_model", table_name="embeddings")
    op.drop_table("embeddings")
    op.drop_index("ix_market_comps_ymm_geo", table_name="market_comps")
    op.drop_table("market_comps")
    op.drop_index("ix_scores_listing_id", table_name="scores")
    op.drop_table("scores")
    op.drop_table("vin_reports")
    op.drop_table("vehicles")
    op.drop_index("ix_listings_url_hash", table_name="listings")
    op.drop_table("listings")
    op.drop_table("users")
    op.execute("DROP EXTENSION IF EXISTS vector")
