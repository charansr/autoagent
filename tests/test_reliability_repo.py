import asyncpg
import pytest

from app.config import get_settings
from app.repositories.reliability_repository import ReliabilityRepository
from scoring.reliability import ReliabilitySignals


@pytest.mark.integration
async def test_roundtrip_and_ttl():
    pool = await asyncpg.create_pool(
        dsn=get_settings().DATABASE_URL, min_size=1, max_size=3
    )  # Supabase session pooler has few slots
    repo = ReliabilityRepository(pool)
    sig = ReliabilitySignals(engine=2, systemic=True, confidence=0.8)
    try:
        await repo.put("TestMake", "TestModel", 1999, sig)
        assert await repo.get("testmake", "TESTMODEL", 1999) == sig  # case-insensitive
        await pool.execute(
            "UPDATE reliability_signals SET created_at = now() - interval '31 days' WHERE make LIKE 'testmake%'"
        )
        assert await repo.get("testmake", "testmodel", 1999) is None  # expired
    finally:
        await pool.execute("DELETE FROM reliability_signals WHERE make LIKE 'testmake%'")
        await pool.close()


@pytest.mark.integration
async def test_embedding_search_matches_case_insensitively_and_can_filter_by_source():
    import asyncpg

    from app.config import get_settings
    from app.repositories.embedding_repository import EmbeddingRepository

    pool = await asyncpg.create_pool(get_settings().DATABASE_URL, min_size=1, max_size=2)
    vec = [0.01] * 1536
    seeded = await pool.fetchval(
        "INSERT INTO embeddings (content, embedding, source, make, model, year_min, year_max) "
        "VALUES ('repo test chunk', $1::vector, 'nhtsa', 'Toyota', '4Runner', 2018, 2018) RETURNING id",
        str(vec),
    )
    try:
        repo = EmbeddingRepository(pool, 0.0)
        # the scraper says "4RUNNER", the corpus says "4Runner"
        any_src = await repo.search("Toyota", "4RUNNER", 2018, vec, limit=3, min_similarity=-1.0)
        assert any_src, "case mismatch must not hide the 4Runner corpus"
        # reliability scoring uses discussion sources only; none are model-tagged yet
        assert (
            await repo.search(
                "Toyota", "4RUNNER", 2018, vec, limit=3, min_similarity=-1.0, sources=("reddit",)
            )
            == []
        )
    finally:
        await pool.execute("DELETE FROM embeddings WHERE id = $1", seeded)
        await pool.close()
