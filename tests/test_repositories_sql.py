"""Every repository method against a real Postgres. Unit tests use fakes, so a query that
Postgres rejects (it happened: get_comp_set's untyped `$3 - $4` broke every new analysis) only
shows up here. Free; runs in CI."""

import uuid
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

from app.config import get_settings
from app.repositories.listing_repository import ListingRepository
from app.repositories.market_comps_repository import MarketCompsRepository
from app.repositories.scores_repository import ScoresRepository
from app.repositories.usage_repository import UsageRepository
from app.repositories.user_repository import EmailTaken, UserRepository
from tests.dbutil import ensure_user

pytestmark = pytest.mark.integration


@pytest.fixture
async def pool():
    p = await asyncpg.create_pool(get_settings().DATABASE_URL, min_size=1, max_size=2)
    yield p
    await p.close()


async def test_listing_comps_and_scores_queries(pool):
    listings, comps, scores = (
        ListingRepository(pool),
        MarketCompsRepository(pool),
        ScoresRepository(pool),
    )
    make, url = "ZzRepo", f"https://example.test/sql/{uuid.uuid4()}"
    rec = await listings.create(
        url=url, platform="craigslist", title="t", price=8000, year=2010, make=make, model="M",
        mileage=90_000, description="d",
    )  # fmt: skip
    try:
        stored = await listings.get_by_id(rec.id)
        assert stored.url == url and type(stored.price) is float
        assert (await listings.get_by_url_hash(rec.url_hash)).id == rec.id
        await comps.add_from_listing(rec.id, make, "M", 2010, 8000, 90_000)
        await comps.add_from_listing(rec.id, make, "M", 2010, 7500, 91_000)  # price drop
        assert (await comps.get_comp_set(make, "M", 2010)).prices == [7500.0]
        # Re-scoring a listing must not compare it with its own earlier entry.
        assert (await comps.get_comp_set(make, "M", 2010, exclude_listing_id=rec.id)).prices == []
        near = await comps.get_comp_set("zzrepo", "m", 2011)  # +-2 years, case-insensitive
        assert near.nearby and len(near.prices) == 1

        await scores.create(rec.id, 50.0, None, 400.0, {"a": 1})
        await scores.update_explain_json(rec.id, {"narrative": "n"})
        got = await scores.get_by_listing_id(rec.id)
        assert (got.deal_score, got.risk_score, got.explain_json) == (
            50.0,
            None,
            {"narrative": "n"},
        )
    finally:
        await pool.execute("DELETE FROM market_comps WHERE make = $1", make)
        await pool.execute("DELETE FROM scores WHERE listing_id = $1::uuid", rec.id)
        await pool.execute("DELETE FROM listings WHERE id = $1::uuid", rec.id)


async def test_user_and_usage_queries(pool):
    users, usage = UserRepository(pool), UsageRepository(pool)
    existing = await ensure_user(pool)
    uid, email = str(uuid.uuid4()), f"{uuid.uuid4()}@example.test"
    start = datetime.now(UTC) - timedelta(minutes=1)
    try:
        made = await users.upsert(
            user_id=uid, email=email, zip_code="94568", age_bracket=None, monthly_mileage_est=None
        )
        assert made.id == uid and (await users.get_by_user_id(uid)).zip_code == "94568"
        assert await users.create(user_id=uid, email=email) is None  # already there: no error
        with pytest.raises(EmailTaken):
            await users.upsert(
                user_id=str(uuid.uuid4()),
                email=email,
                zip_code=None,
                age_bracket=None,
                monthly_mileage_est=None,
            )
        before = await usage.spend_since(start)
        for who in (existing, str(uuid.uuid4())):  # an unknown user must not lose the cost row
            await usage.log(
                user_id=who,
                endpoint="test:sql",
                model="m",
                prompt_tokens=1,
                completion_tokens=1,
                cost_usd=0.25,
            )
        assert await usage.spend_since(start) == pytest.approx(before + 0.5)
    finally:
        await pool.execute("DELETE FROM llm_usage WHERE endpoint = 'test:sql'")
        await pool.execute("DELETE FROM users WHERE id = $1::uuid", uid)


async def test_analyze_pipeline_runs_on_real_sql_and_rescores_in_place(pool):
    """The whole scorecard pipeline with real repositories; only NHTSA, fuel and the LLM faked."""
    from app.repositories.embedding_repository import EmbeddingRepository
    from app.repositories.reliability_repository import ReliabilityRepository
    from app.services.analysis import Analyzer, ListingPayload
    from tests.test_analysis import LLM, NHTSA, Fuel

    class ZeroVector(LLM):
        async def embed(self, text, **kw):
            return [0.01] * 1536

    scores = ScoresRepository(pool)
    analyzer = Analyzer(
        ListingRepository(pool), MarketCompsRepository(pool), scores, NHTSA(), ZeroVector(),
        EmbeddingRepository(pool, 0.6), ReliabilityRepository(pool), Fuel(),
    )  # fmt: skip
    payload = ListingPayload(
        url=f"https://sfbay.craigslist.org/e2e/{uuid.uuid4()}", platform="craigslist", title="t",
        price=9000, year=2015, make="ZzPipe", model="M", mileage=80_000, description="d",
    )  # fmt: skip
    first = await analyzer.analyze(payload)
    try:
        assert first.cached is False
        assert (await analyzer.analyze(payload)).cached is True
        await scores.update_explain_json(first.listing_id, {"narrative": "old"})
        await pool.execute(
            "UPDATE scores SET scored_at = now() - interval '2 days' WHERE listing_id = $1::uuid",
            first.listing_id,
        )
        again = await analyzer.analyze(payload.model_copy(update={"price": 7000}))
        assert again.cached is False and again.listing_id == first.listing_id
        assert again.scores.explain_json is None  # it described the old numbers
    finally:
        await pool.execute("DELETE FROM market_comps WHERE make = 'ZzPipe'")
        await pool.execute("DELETE FROM scores WHERE listing_id = $1::uuid", first.listing_id)
        await pool.execute("DELETE FROM listings WHERE id = $1::uuid", first.listing_id)


async def test_preferences_and_alerts_sql(pool):
    from app.repositories.alerts_repository import AlertsRepository
    from app.repositories.failed_jobs_repository import FailedJobsRepository
    from app.repositories.preferences_repository import FIELDS, PreferencesRepository

    user_id = str(uuid.uuid4())
    await pool.execute(
        "INSERT INTO users (id, email, zip_code) VALUES ($1::uuid, $2, '94568')",
        user_id, f"{user_id}@example.test",
    )  # fmt: skip
    prefs, alerts = PreferencesRepository(pool), AlertsRepository(pool)
    values = {**dict.fromkeys(FIELDS), "make": "Honda", "model": "Civic",
              "radius_miles": 50, "notify_email": True}  # fmt: skip
    listing = await ListingRepository(pool).create(
        url=f"https://example.test/{uuid.uuid4()}", platform="cars_com", title="t", price=9000,
        year=2015, make="ZzAlert", model="M", mileage=1, description="d",
    )  # fmt: skip
    try:
        mine = await prefs.create(user_id, values, limit=1)
        assert mine.make == "Honda" and mine.year_min is None and mine.zip_code
        assert await prefs.create(user_id, values, limit=1) is None  # limit
        assert [p.id for p in await prefs.list_for_user(user_id)] == [mine.id]
        assert mine.id in [p.id for p in await prefs.active()]
        assert [p.id for p in await prefs.active([mine.id])] == [mine.id]

        alert_id = await alerts.create(user_id, listing.id, mine.id)
        assert await alerts.create(user_id, listing.id, mine.id) == alert_id  # not yet emailed
        sent = await alerts.claim(alert_id)
        assert sent.price == 9000 and sent.deal_score is None and "@" in sent.email
        assert await alerts.claim(alert_id) is None
        assert await alerts.create(user_id, listing.id, mine.id) is None  # already emailed
        await alerts.release(alert_id)
        assert await alerts.claim(alert_id) is not None

        assert await alerts.mark_opened(str(uuid.uuid4()), alert_id) is False  # not yours
        assert await alerts.mark_opened(user_id, alert_id) is True
        [row] = await alerts.list_for_user(user_id)
        assert row.opened_at is not None

        # deleting a search keeps the alerts it already produced
        assert await prefs.delete(str(uuid.uuid4()), mine.id) is False
        assert await prefs.delete(user_id, mine.id) is True
        assert len(await alerts.list_for_user(user_id)) == 1

        await FailedJobsRepository(pool).record("t", [alert_id], "boom")
    finally:
        await pool.execute("DELETE FROM failed_jobs WHERE task = 't'")
        await pool.execute("DELETE FROM alerts WHERE user_id = $1::uuid", user_id)
        await pool.execute("DELETE FROM user_preferences WHERE user_id = $1::uuid", user_id)
        await pool.execute("DELETE FROM listings WHERE id = $1::uuid", listing.id)
        await pool.execute("DELETE FROM users WHERE id = $1::uuid", user_id)


async def test_listing_status_default_is_plain_active(pool):
    # 431a979cc62b created the default as the text "'active'" (quotes included); 0009 fixes it.
    default = await pool.fetchval(
        "SELECT column_default FROM information_schema.columns "
        "WHERE table_name = 'listings' AND column_name = 'status'"
    )
    assert default == "'active'::text"


async def test_concurrent_preference_creates_respect_the_limit(pool):
    import asyncio

    from app.repositories.preferences_repository import FIELDS, PreferencesRepository

    user_id = str(uuid.uuid4())
    await pool.execute(
        "INSERT INTO users (id, email) VALUES ($1::uuid, $2)", user_id, f"{user_id}@example.test"
    )
    values = {**dict.fromkeys(FIELDS), "make": "Honda", "model": "Civic",
              "radius_miles": 50, "notify_email": True}  # fmt: skip
    prefs = PreferencesRepository(pool)
    try:
        for _ in range(10):  # a race is probabilistic: give it many chances
            await pool.execute("DELETE FROM user_preferences WHERE user_id = $1::uuid", user_id)
            made = await asyncio.gather(*(prefs.create(user_id, values, limit=1) for _ in range(2)))
            assert sum(p is not None for p in made) == 1
    finally:
        await pool.execute("DELETE FROM user_preferences WHERE user_id = $1::uuid", user_id)
        await pool.execute("DELETE FROM users WHERE id = $1::uuid", user_id)
