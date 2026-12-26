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
    similarity: float = 0.0  # cosine, 0-1


class EmbeddingRepository:
    def __init__(self, pool: asyncpg.Pool, similarity_threshold: float):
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
        """The chunks closest to the query for one make, model and year, best first. Empty when
        even the best match is below the similarity threshold.

        The metadata filter is what prevents cross-model contamination: a question about a Civic
        never surfaces a Silverado complaint, however similar the wording. With filters this
        selective Postgres normally uses the (make, model) index and ranks the matches exactly;
        if it picks the HNSW index instead, the filter applies after the approximate scan."""
        # asyncpg has no pgvector codec, so the vector travels as text and is cast in SQL.
        query_vec = json.dumps(query_embedding)

        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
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
        # Only the best chunk is gated; weaker neighbours still give the model context.
        if not chunks or chunks[0].similarity < min_similarity:
            return []
        return chunks
