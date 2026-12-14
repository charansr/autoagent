import json
from dataclasses import dataclass, field

import asyncpg


@dataclass
class EmbeddingChunk:
    content: str
    source: str
    make: str | None
    model: str | None
    year_min: int | None
    year_max: int | None
    tags: list[str] = field(default_factory=list)
    similarity: float = 0.0  # cosine similarity 0–1; caller uses this for threshold gating


class EmbeddingRepository:
    def __init__(self, pool: asyncpg.Pool, similarity_threshold: float):
        # Minimum cosine similarity for a retrieval result to be considered reliable
        # (Settings.SIMILARITY_THRESHOLD). Below it the top chunk is too semantically
        # distant — the corpus has no meaningful data for this YMM query. The caller
        # treats an empty return value as rag_reliability_score=None and redistributes
        # its weight.
        self._pool = pool
        self._similarity_threshold = similarity_threshold

    async def search(
        self,
        make: str,
        model: str,
        year: int,
        query_embedding: list[float],
        limit: int = 5,
        min_similarity: float | None = None,
        sources: tuple[str, ...] | None = None,
    ) -> list[EmbeddingChunk]:
        # Serialize the query vector the same way we serialise stored vectors:
        # a JSON array string cast to ::vector(1536) in SQL.
        # asyncpg has no native codec for pgvector, so the string-cast pattern
        # is the standard workaround.
        query_vec = json.dumps(query_embedding)

        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                # -----------------------------------------------------------
                # Step 1: Metadata pre-filter (WHERE clause).
                #
                # The WHERE runs BEFORE the vector search — it narrows the
                # candidate set so the similarity scan touches fewer rows.
                # This is the key architectural choice that prevents
                # cross-model contamination: a query about a 2019 Civic
                # will never surface Silverado complaints, even if the text
                # happens to be semantically similar.
                #
                # year_min <= $4 AND year_max >= $4 means "the chunk's year
                # range covers the listing's year". For NHTSA complaints
                # year_min = year_max = exact year, so this is an exact
                # match. For Reddit posts that mention a year range, it's a
                # proper range overlap check.
                #
                # Step 2: Vector similarity (ORDER BY <=>).
                #
                # <=> is pgvector's cosine distance operator.
                # Cosine distance = 1 − cosine similarity.
                # ORDER BY <=> ASC means "most similar first".
                #
                # We compute similarity = 1 − distance in the SELECT so the
                # caller can apply a threshold ("if similarity < 0.75, skip")
                # without doing the arithmetic themselves.
                #
                # Step 3: LIMIT 5.
                #
                # The PRD specifies top-5 chunks for the RAG sub-score.
                # Five chunks give enough signal for a sentiment average
                # without overwhelming the LLM context window.
                # -----------------------------------------------------------
                """
                SELECT content, source, make, model, year_min, year_max, tags,
                       1 - (embedding <=> $1::vector(1536)) AS similarity
                FROM   embeddings
                WHERE  lower(make)  = lower($2)
                  AND  lower(model) = lower($3)
                  AND  year_min  <= $4
                  AND  year_max  >= $4
                  AND  ($6::text[] IS NULL OR source = ANY($6))
                ORDER  BY embedding <=> $1::vector(1536)
                LIMIT  $5
                """,
                query_vec,
                make,
                model,
                year,
                limit,
                list(sources) if sources else None,
            )

        chunks = [
            EmbeddingChunk(
                content=row["content"],
                source=row["source"],
                make=row["make"],
                model=row["model"],
                year_min=row["year_min"],
                year_max=row["year_max"],
                tags=list(row["tags"] or []),
                similarity=float(row["similarity"]),
            )
            for row in rows
        ]

        if min_similarity is None:
            min_similarity = self._similarity_threshold
        # Threshold gate: if the best chunk doesn't clear min_similarity,
        # the corpus has nothing reliable for this query. Return [] so the
        # caller can set rag_reliability_score=None and redistribute weight.
        # We check only chunks[0] because results are sorted best-first —
        # if the top result fails, every subsequent one will too.
        if not chunks or chunks[0].similarity < min_similarity:
            return []
        return chunks
