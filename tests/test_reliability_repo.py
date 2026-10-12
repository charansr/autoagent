import asyncpg
import pytest

from app.config import get_settings
from app.repositories.reliability_repository import ReliabilityRepository
from scoring.reliability import ReliabilitySignals


@pytest.mark.integration
async def test_roundtrip_and_ttl():
    pool = await asyncpg.create_pool(dsn=get_settings().DATABASE_URL)
    repo = ReliabilityRepository(pool)
    sig = ReliabilitySignals(engine=2, systemic=True, confidence=0.8)
    try:
        await repo.put("TestMake", "TestModel", 1999, sig)
        assert await repo.get("testmake", "TESTMODEL", 1999) == sig  # case-insensitive
        await pool.execute(
            "UPDATE reliability_signals SET created_at = now() - interval '31 days' WHERE make='testmake'"
        )
        assert await repo.get("testmake", "testmodel", 1999) is None  # expired
    finally:
        await pool.execute("DELETE FROM reliability_signals WHERE make='testmake'")
        await pool.close()
