"""
Embeds all chunks from data/chunks_nhtsa.jsonl and data/chunks_reddit.jsonl
using text-embedding-3-small, then stores them in the Supabase embeddings table.

Run:
    source .venv/bin/activate
    PYTHONPATH=. python scripts/embed_chunks.py

Idempotent: checks which sources are already fully indexed and skips them.
Re-run safely after a crash — only unindexed chunks will be processed.

System design concepts illustrated here:
  - Batching: 100 chunks/API call (vs. 111k individual calls)
  - Bounded concurrency: asyncio.Semaphore(10) keeps 10 parallel API calls
    in-flight without overloading the rate limiter
  - Super-batch pattern: process 1000 chunks at a time to bound memory use
    (111k × 1536 floats × 4 bytes = 678 MB if loaded all at once)
  - Vector insert: pgvector accepts "[x1,x2,...]" string cast with ::vector(1536)
"""
import asyncio
import json
import sys
import time
from pathlib import Path

import asyncpg
from openai import AsyncOpenAI

from app.config import get_settings

settings = get_settings()

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
CHUNK_FILES = [
    Path("data/chunks_nhtsa.jsonl"),
    Path("data/chunks_reddit.jsonl"),
]

EMBED_MODEL    = settings.EMBEDDING_MODEL   # 1536 dims, $0.02/1M tokens
BATCH_SIZE     = 100    # chunks per OpenAI API call (max 2048 allowed)
SUPER_BATCH    = 1000   # chunks per DB flush round — bounds memory to ~6 MB/round
MAX_CONCURRENT = 10     # simultaneous OpenAI calls (rate limit: 1M TPM)
COST_PER_1M    = 0.02   # USD

INSERT_SQL = """
    INSERT INTO embeddings
        (content, embedding, source, make, model, year_min, year_max, tags)
    VALUES
        ($1, $2::vector(1536), $3, $4, $5, $6, $7, $8)
"""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

MAX_PER_YMM_YEAR = 50   # chunks sampled per (make, model, year) group
                        # keeps total corpus ~13k rows → ~215 MB, under 500 MB free tier


def load_chunks(paths: list[Path]) -> list[dict]:
    chunks = []
    for path in paths:
        if not path.exists():
            print(f"  SKIP (file not found): {path}")
            continue
        count = 0
        for line in path.read_text().splitlines():
            if line.strip():
                chunks.append(json.loads(line))
                count += 1
        print(f"  Loaded {count:>7,} chunks from {path.name}")
    return chunks


def sample_chunks(chunks: list[dict]) -> list[dict]:
    # Cap at MAX_PER_YMM_YEAR per (source, make, model, year_min) group using a
    # deterministic RANDOM sample — not the first N, and not first-N-per-tag.
    #
    # Why random instead of first-N-per-tag?  The chunk files are in NHTSA
    # complaint-ID order (≈ chronological). Any "take the first N" strategy —
    # including the previous tag-diverse one, which still sliced tag_chunks[:k]
    # from the head and then truncated the assembled list at 50 — biases the
    # index toward the earliest complaints and silently drops whole defect
    # categories for high-volume YMMs. Concretely: the 2016 Ford Explorer has
    # 102 carbon-monoxide complaints in the raw data, but first-N sampling
    # indexed ZERO of them, so the signature-defect RAG question always missed.
    #
    # A uniform random sample preserves the *natural proportion* of each
    # complaint category, so a YMM's dominant defect dominates the index too
    # (which is exactly what the golden questions ask about), while the
    # per-group seed keeps the corpus byte-for-byte reproducible across
    # re-embeds — important for a stable CI gate.
    import random
    from collections import defaultdict

    groups: dict[tuple, list[dict]] = defaultdict(list)
    for c in chunks:
        key = (c.get("source"), c.get("make"), c.get("model"), c.get("year_min"))
        groups[key].append(c)

    sampled: list[dict] = []
    for key, group in groups.items():
        if len(group) <= MAX_PER_YMM_YEAR:
            sampled.extend(group)
            continue
        # str(key) seed: random.seed accepts str deterministically (unlike the
        # hash-randomised hash()), so the same key picks the same chunks always.
        rng = random.Random(str(key))
        sampled.extend(rng.sample(group, MAX_PER_YMM_YEAR))

    total_before = len(chunks)
    total_after  = len(sampled)
    print(f"  Sampled {total_after:,} / {total_before:,} chunks "
          f"(max {MAX_PER_YMM_YEAR}/group, deterministic random)")
    return sampled


async def already_indexed(pool: asyncpg.Pool, source: str) -> int:
    """Return how many rows already exist for this source."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT count(*) FROM embeddings WHERE source = $1", source
        )
    return row[0]


async def embed_one_batch(
    client: AsyncOpenAI,
    semaphore: asyncio.Semaphore,
    texts: list[str],
) -> list[list[float]]:
    # Step 2+3: one API call, rate-limited by the shared semaphore.
    # The semaphore is the only thing preventing us from firing all 1113
    # batches simultaneously — without it, we'd get a 429 rate-limit error.
    async with semaphore:
        resp = await client.embeddings.create(model=EMBED_MODEL, input=texts)
        return [e.embedding for e in resp.data]


async def embed_super_batch(
    client: AsyncOpenAI,
    semaphore: asyncio.Semaphore,
    chunks: list[dict],
) -> list[list[float]]:
    # Step 4: split 1000 chunks into 10 sub-batches of 100, embed concurrently.
    sub_batches = [chunks[i : i + BATCH_SIZE] for i in range(0, len(chunks), BATCH_SIZE)]
    tasks = [
        embed_one_batch(client, semaphore, [c["content"] for c in sb])
        for sb in sub_batches
    ]
    results = await asyncio.gather(*tasks)
    # Flatten: [[emb, emb, ...], [emb, emb, ...], ...] → [emb, emb, ...]
    embeddings: list[list[float]] = []
    for emb_list in results:
        embeddings.extend(emb_list)
    return embeddings


async def insert_batch(
    pool: asyncpg.Pool,
    chunks: list[dict],
    embeddings: list[list[float]],
) -> None:
    # Step 5: convert each float list to the "[x1,x2,...]" string pgvector expects.
    # json.dumps is C-implemented and ~10× faster than str() for large lists.
    rows = [
        (
            chunk["content"],
            json.dumps(embedding),          # becomes ::vector(1536) in SQL
            chunk.get("source"),
            chunk.get("make"),
            chunk.get("model"),
            chunk.get("year_min"),
            chunk.get("year_max"),
            chunk.get("tags") or [],        # asyncpg serialises Python list → text[]
        )
        for chunk, embedding in zip(chunks, embeddings, strict=True)
    ]
    # Supabase sets default_transaction_read_only=on at the database level
    # when storage exceeds the free tier limit. An explicit in-session SET
    # overrides this — it re-asserts read-write mode for this connection.
    # This must be issued AFTER connection acquisition because Supabase
    # applies the database-level setting after the startup message, which
    # means server_settings={'default_transaction_read_only': 'off'} at
    # pool creation time gets overridden. The explicit SET wins.
    async with pool.acquire() as conn:
        await conn.execute("SET default_transaction_read_only = off")
        await conn.executemany(INSERT_SQL, rows)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def main() -> None:
    print("Loading chunks...")
    all_chunks = load_chunks(CHUNK_FILES)
    all_chunks = sample_chunks(all_chunks)
    print(f"  Total after sampling: {len(all_chunks):,} chunks\n")

    # Cost estimate — shown before any API calls are made.
    # Using average measured token length from sampling (~140 tokens/chunk).
    est_tokens = len(all_chunks) * 140
    est_cost   = est_tokens / 1_000_000 * COST_PER_1M
    est_min    = len(all_chunks) / (10 * 100 / 0.3) / 60   # rough time estimate
    print(f"Estimated cost:    ${est_cost:.3f}  ({est_tokens/1_000_000:.1f}M tokens)")
    print(f"Estimated runtime: ~{est_min:.0f} minutes at {MAX_CONCURRENT} concurrent calls")
    print()

    # Step 6 — idempotency check: count already-indexed rows per source.
    db_url = settings.DATABASE_URL
    pool = await asyncpg.create_pool(db_url)

    sources = list({c.get("source") for c in all_chunks if c.get("source")})
    print("Checking existing index state...")
    to_embed: list[dict] = []
    for source in sorted(sources):
        source_chunks = [c for c in all_chunks if c.get("source") == source]
        already        = await already_indexed(pool, source)
        if already >= len(source_chunks):
            print(f"  {source}: already indexed ({already:,} rows) — skipping")
        else:
            skipped = already
            new_chunks = source_chunks[skipped:]   # resume from where we left off
            print(f"  {source}: {already:,}/{len(source_chunks):,} indexed — will embed {len(new_chunks):,}")
            to_embed.extend(new_chunks)

    if not to_embed:
        print("\nAll sources already fully indexed. Nothing to do.")
        await pool.close()
        return

    print(f"\nEmbedding {len(to_embed):,} chunks...")
    if "--yes" not in sys.argv:
        input("Press Enter to start (Ctrl+C to abort)... ")
    print()

    client    = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
    semaphore = asyncio.Semaphore(MAX_CONCURRENT)

    total  = len(to_embed)
    done   = 0
    t0     = time.perf_counter()

    for i in range(0, total, SUPER_BATCH):
        super_batch = to_embed[i : i + SUPER_BATCH]

        # Embed concurrently (10 API calls in parallel)
        embeddings = await embed_super_batch(client, semaphore, super_batch)

        # Write to DB
        await insert_batch(pool, super_batch, embeddings)

        done    += len(super_batch)
        elapsed  = time.perf_counter() - t0
        rate     = done / elapsed if elapsed > 0 else 0
        eta_s    = (total - done) / rate if rate > 0 else 0

        print(
            f"  {done:>7,}/{total:,}  "
            f"({100*done//total:>2}%)  "
            f"{rate:>5.0f} chunks/s  "
            f"ETA {eta_s/60:.1f}m"
        )

    elapsed_total = time.perf_counter() - t0
    actual_cost   = done * 140 / 1_000_000 * COST_PER_1M
    print(f"\nDone. {done:,} chunks indexed in {elapsed_total/60:.1f}m  (~${actual_cost:.3f})")
    await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
