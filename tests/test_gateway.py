"""Phase 1: usage logging, the $5/day breaker, and the /listings + /quota endpoints.
Everything is faked: no DB, no OpenAI."""

import logging
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from openai.types.create_embedding_response import Usage as EmbUsage

import app.dependencies as deps
from app.config import Settings
from app.limiter import limiter
from app.repositories.listing_repository import ListingRecord
from app.repositories.scores_repository import ScoreRecord
from app.routes.listings import router as listings_router
from app.routes.quota import router as quota_router
from app.services.counters import MemoryCounters
from app.services.llm import LLMService
from app.services.score_text import EXPLAIN_VERSION


def make_settings(**kw) -> Settings:
    base = {"DATABASE_URL": "postgresql://u:p@h/db", "OPENAI_API_KEY": "sk-test"}
    return Settings(_env_file=None, SUPABASE_URL="https://abc.supabase.co", **{**base, **kw})


class FakeUsage:
    """Stands in for UsageRepository: rows are (created_at, cost)."""

    def __init__(self, rows=()):
        self.rows = list(rows)
        self.logged: list[dict] = []

    async def log(self, **row):
        self.logged.append(row)

    async def spend_since(self, start):
        return sum(c for t, c in self.rows if t >= start)


# --- cost -------------------------------------------------------------------


def test_cost_usd_uses_per_model_price_table():
    # gpt-5-nano: $0.05 in / $0.40 out per 1M tokens
    assert make_settings().cost_usd("gpt-5-nano", 1_000_000, 1_000_000) == pytest.approx(0.45)


def test_unknown_model_is_priced_pessimistically_not_free():
    # A free fallback would silently disable the breaker for a newly configured model.
    assert make_settings().cost_usd("brand-new-model", 1_000_000, 0) > 1.0


# --- gateway logging --------------------------------------------------------


class FakeEmbeddings:
    async def create(self, model, input):
        return SimpleNamespace(
            data=[SimpleNamespace(embedding=[0.1]) for _ in input],
            # The real embeddings Usage has no completion_tokens attribute.
            usage=EmbUsage(prompt_tokens=2_000_000, total_tokens=2_000_000),
        )


async def test_embed_logs_usage_row_with_cost():
    usage = FakeUsage()
    svc = LLMService(make_settings(), usage)
    svc._client = SimpleNamespace(embeddings=FakeEmbeddings())

    assert await svc.embed("hi", endpoint="/x") == [0.1]

    (row,) = usage.logged
    assert row["endpoint"] == "/x"
    assert row["model"] == "text-embedding-3-small"
    assert row["prompt_tokens"] == 2_000_000
    assert row["cost_usd"] == pytest.approx(0.04)  # $0.02 / 1M


async def test_usage_logging_failure_does_not_fail_the_request():
    class Broken(FakeUsage):
        async def log(self, **row):
            raise RuntimeError("db down")

    svc = LLMService(make_settings(), Broken())
    svc._client = SimpleNamespace(embeddings=FakeEmbeddings())
    assert await svc.embed("hi") == [0.1]


# --- circuit breaker --------------------------------------------------------


def request_with(usage, budget=5.0):
    state = SimpleNamespace(usage=usage, settings=make_settings(DAILY_LLM_BUDGET_USD=budget))
    return SimpleNamespace(app=SimpleNamespace(state=state))


def freeze(monkeypatch, now):
    monkeypatch.setattr(deps, "_utcnow", lambda: now)


NOON = datetime(2026, 3, 1, 12, tzinfo=UTC)


async def test_breaker_trips_at_budget_with_reset_at(monkeypatch):
    freeze(monkeypatch, NOON)
    usage = FakeUsage([(datetime(2026, 3, 1, 1, tzinfo=UTC), 5.0)])
    with pytest.raises(HTTPException) as e:
        await deps.require_llm_budget(request_with(usage))
    assert e.value.status_code == 503
    assert e.value.detail["reset_at"] == "2026-03-02T00:00:00+00:00"


async def test_breaker_passes_under_budget_and_warns_at_80_percent(monkeypatch, caplog):
    freeze(monkeypatch, NOON)
    usage = FakeUsage([(datetime(2026, 3, 1, 1, tzinfo=UTC), 4.0)])
    with caplog.at_level(logging.WARNING):
        await deps.require_llm_budget(request_with(usage))
    assert "80%" in caplog.text


async def test_breaker_resets_next_utc_day(monkeypatch):
    usage = FakeUsage([(datetime(2026, 3, 1, 23, tzinfo=UTC), 9.0)])
    freeze(monkeypatch, datetime(2026, 3, 1, 23, 59, tzinfo=UTC))
    with pytest.raises(HTTPException):
        await deps.require_llm_budget(request_with(usage))
    freeze(monkeypatch, datetime(2026, 3, 2, 0, 1, tzinfo=UTC))
    await deps.require_llm_budget(request_with(usage))  # yesterday's spend no longer counts


# --- endpoints --------------------------------------------------------------

LISTING = ListingRecord(
    id=uuid.uuid4(), url_hash="h", platform="craigslist", title="2018 Civic", price=15000.0,
    year=2018, make="Honda", model="Civic", mileage=40000, description="d",
    seller_info=None, status="active", scraped_at=None,
)  # fmt: skip
SCORES = ScoreRecord(
    id="s1", listing_id="l1", deal_score=70.0, risk_score=30.0, monthly_cost=600.0,
    score_components_json={"deal": {}}, explain_json={"narrative": "n", "v": EXPLAIN_VERSION},
    scored_at=datetime.now(UTC),
)  # fmt: skip


class FakeListings:
    async def get_by_id(self, listing_id):
        return LISTING if listing_id == "l1" else None


class FakeScores:
    async def get_by_listing_id(self, listing_id):
        return SCORES


class FakeCopilot:
    async def user_message_window(self, user_id, window):
        return 0, None


class FakeSaved:
    async def exists(self, user_id, listing_id):
        return user_id == "user-1" and listing_id == "l1"


def client(usage):
    app = FastAPI()
    app.state.limiter = limiter
    app.state.usage = usage
    app.state.counters = MemoryCounters()
    app.state.settings = make_settings(DAILY_LLM_BUDGET_USD=10.0)
    app.include_router(listings_router)
    app.include_router(quota_router)
    app.dependency_overrides[deps.get_current_user_id] = lambda: "user-1"
    app.dependency_overrides[deps.get_listing_repo] = FakeListings
    app.dependency_overrides[deps.get_scores_repo] = FakeScores
    app.dependency_overrides[deps.get_saved_repo] = FakeSaved
    app.dependency_overrides[deps.get_copilot_repo] = FakeCopilot
    return TestClient(app)


def test_get_listing_returns_listing_with_scorecard():
    body = client(FakeUsage()).get("/api/v1/listings/l1").json()
    assert body["title"] == "2018 Civic"
    assert body["scores"] == {"deal_score": 70.0, "risk_score": 30.0, "monthly_cost": 600.0}
    assert body["explanation"] == {"narrative": "n", "v": EXPLAIN_VERSION}
    assert body["saved"] is True
    assert body["url"] is None  # listings analysed before 0007 have no stored URL


def test_get_listing_404():
    assert client(FakeUsage()).get("/api/v1/listings/nope").status_code == 404


def test_quota_reports_spend_vs_budget_and_ip_limit():
    usage = FakeUsage([(datetime.now(UTC), 2.5)])
    body = client(usage).get("/api/v1/quota").json()
    assert body["spend_today_usd"] == pytest.approx(2.5)
    assert body["daily_budget_usd"] == 10.0
    assert body["analyze_limit"] == 10
    assert body["analyze_remaining"] == 10  # nothing analyzed from this IP yet


# --- breaker vs cache hits --------------------------------------------------


def test_analyze_cache_hit_still_served_when_budget_is_exhausted():
    from app.routes.analyze import router as analyze_router

    class Cached:
        async def get_by_url_hash(self, h):
            return LISTING

    c = client(FakeUsage([(datetime.now(UTC), 99.0)]))  # budget is 10
    c.app.include_router(analyze_router)
    for dep in (
        deps.get_fuel_client,
        deps.get_market_comps_repo,
        deps.get_nhtsa_client,
        deps.get_llm_service,
        deps.get_embedding_repo,
        deps.get_reliability_repo,
    ):
        c.app.dependency_overrides[dep] = lambda: None
    c.app.dependency_overrides[deps.get_listing_repo] = Cached

    class NoProfile:
        async def get_by_user_id(self, user_id):
            return None

    c.app.dependency_overrides[deps.get_user_repo] = NoProfile
    payload = {
        "url": "https://sfbay.craigslist.org/u", "platform": "craigslist", "title": "t", "price": 1, "year": 2018,
        "make": "Honda", "model": "Civic", "mileage": 1, "description": "d",
    }  # fmt: skip

    r = c.post("/api/v1/analyze", json=payload)
    assert r.status_code == 200 and r.json()["cached"] is True


def test_listing_with_no_explanation_yet_still_loads():
    # a freshly analysed listing has explain_json = NULL (regressed once: .get on None -> 500)
    class FreshScores:
        async def get_by_listing_id(self, listing_id):
            return ScoreRecord(**{**SCORES.__dict__, "explain_json": None})

    c = client(FakeUsage())
    c.app.dependency_overrides[deps.get_scores_repo] = FreshScores
    r = c.get("/api/v1/listings/l1")
    assert r.status_code == 200 and r.json()["explanation"] is None


def test_stale_explanation_is_hidden_so_the_sidebar_regenerates_it():
    class StaleScores:
        async def get_by_listing_id(self, listing_id):
            return ScoreRecord(**{**SCORES.__dict__, "explain_json": {"narrative": "old prompt"}})

    c = client(FakeUsage())
    c.app.dependency_overrides[deps.get_scores_repo] = StaleScores
    assert c.get("/api/v1/listings/l1").json()["explanation"] is None


def test_judge_model_is_priced():
    assert make_settings().cost_usd("gpt-4.1-nano", 1_000_000, 0) == pytest.approx(0.10)


# --- auth -------------------------------------------------------------------


def test_all_four_endpoints_reject_requests_without_a_token():
    c = client(FakeUsage())
    from app.routes.analyze import router as analyze_router
    from app.routes.explain import router as explain_router

    c.app.include_router(analyze_router)
    c.app.include_router(explain_router)
    del c.app.dependency_overrides[deps.get_current_user_id]  # real JWT dependency
    calls = [
        c.get("/api/v1/quota"),
        c.get("/api/v1/listings/l1"),
        c.post("/api/v1/listings/l1/explain"),
        c.post("/api/v1/analyze", json={}),
    ]
    assert [r.status_code for r in calls] == [401, 401, 401, 401]


def test_bad_token_is_rejected_with_401():
    c = client(FakeUsage())
    del c.app.dependency_overrides[deps.get_current_user_id]
    c.app.state.jwks = {"keys": []}
    r = c.get("/api/v1/quota", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401


async def test_explanation_sends_no_params_that_gpt5_models_reject():
    # gpt-5 family 400s on max_tokens and on any temperature but the default, which silently
    # broke /explain; mocks never saw it because they ignored kwargs.
    seen = {}

    class Completions:
        async def create(self, **kw):
            seen.update(kw)
            msg = SimpleNamespace(content="ok")
            usage = SimpleNamespace(prompt_tokens=1, completion_tokens=1)
            return SimpleNamespace(choices=[SimpleNamespace(message=msg)], usage=usage)

    svc = LLMService(make_settings(), FakeUsage())
    svc._client = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    await svc.generate_explanation({})
    assert not {"max_tokens", "temperature"} & seen.keys()


async def test_explanation_prompt_is_plain_english_and_versioned():
    seen = {}

    class Completions:
        async def create(self, **kw):
            seen.update(kw)
            msg = SimpleNamespace(content="Plain text.")
            usage = SimpleNamespace(prompt_tokens=1, completion_tokens=1)
            return SimpleNamespace(choices=[SimpleNamespace(message=msg)], usage=usage)

    svc = LLMService(make_settings(), FakeUsage())
    svc._client = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    out = await svc.generate_explanation(
        {"deal": {"score": None}, "inputs": {"comp_count": 0}, "risk": {"score": 67}}
    )
    prompt = " ".join(m["content"] for m in seen["messages"])
    assert "Deal Score: not available" in prompt and "_sub" not in prompt
    assert out == {"narrative": "Plain text.", "v": EXPLAIN_VERSION}


def test_quota_lists_this_users_daily_limits():
    body = client(FakeUsage()).get("/api/v1/quota").json()
    assert {q["name"]: q["limit"] for q in body["daily"]} == {
        "Analyses": 20,
        "Comparisons": 10,
        "Seller drafts": 20,
        "Copilot messages (last 24 hours)": 150,
    }


def test_openai_client_has_bounded_timeout_and_retries():
    svc = LLMService(make_settings(LLM_TIMEOUT_S=7), FakeUsage())
    client = svc._client
    assert client.max_retries == 1
    assert client.timeout.read == 7 and client.timeout.connect == 5


def test_cached_explanation_is_served_when_budget_is_exhausted():
    from app.routes.explain import router as explain_router

    c = client(FakeUsage([(datetime.now(UTC), 99.0)]))
    c.app.include_router(explain_router)
    c.app.dependency_overrides[deps.get_llm_service] = lambda: None  # cached path never uses it
    r = c.post("/api/v1/listings/l1/explain")
    assert r.status_code == 200 and r.json()["cached"] is True
