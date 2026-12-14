"""Proactive search: preferences -> searches -> listings -> scores -> alerts -> email.
Apify, SMTP, the database and the scorer are fakes; Celery runs eagerly."""

from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest

from app import worker
from app.clients.apify import ApifyClient
from app.repositories.preferences_repository import Preference
from app.services.proactive import matches, normalize, plan_searches, search_url
from tests.test_gateway import make_settings


def pref(**over):
    base = dict(
        id="p1", user_id="u1", make="Honda", model="Civic", year_min=2014, year_max=2020,
        price_max=12000, mileage_max=100_000, radius_miles=50, min_deal_score=60,
        min_risk_score=None, craigslist_site="sfbay", notify_email=True, zip_code="94568",
    )  # fmt: skip
    return Preference(**{**base, **over})


ITEM = {
    "title": "2016 Honda Civic EX - clean", "price": "9500", "year": "2016", "make": "Honda",
    "model": "Civic EX", "mileage": "82000", "description": "one owner",
    "url": "https://sfbay.craigslist.org/1.html",
}  # fmt: skip


def test_search_urls_carry_the_filters():
    s = plan_searches([pref()])[0]
    cl = search_url("craigslist", s)
    assert cl.startswith("https://sfbay.craigslist.org/search/cta?")
    for part in ("query=Honda+Civic", "postal=94568", "search_distance=50", "max_price=12000"):
        assert part in cl
    cars = search_url("cars_com", s)
    assert "makes%5B%5D=honda" in cars and "models%5B%5D=honda-civic" in cars
    assert "zip=94568" in cars and "list_price_max=12000" in cars


def test_preferences_for_the_same_car_and_area_share_one_scrape_with_the_loosest_filters():
    searches = plan_searches(
        [pref(), pref(id="p2", user_id="u2", price_max=15000, year_min=2010, mileage_max=None)]
    )
    assert {s.platform for s in searches} == {"craigslist", "cars_com"}
    assert len(searches) == 2
    s = searches[0]
    assert s.preference_ids == ["p1", "p2"]
    assert (s.price_max, s.year_min, s.mileage_max) == (15000, 2010, None)


def test_without_a_craigslist_site_only_cars_com_is_searched():
    assert [s.platform for s in plan_searches([pref(craigslist_site=None)])] == ["cars_com"]


def test_normalize_uses_the_preference_model_and_rejects_junk():
    s = plan_searches([pref()])[0]
    p = normalize(ITEM, s)
    assert (p.model, p.price, p.year, p.mileage, p.platform) == (
        "Civic",
        9500,
        2016,
        82000,
        s.platform,
    )
    for bad in ({**ITEM, "price": "0"}, {**ITEM, "mileage": None}, {**ITEM, "url": None},
                {**ITEM, "make": "Toyota"}, {**ITEM, "model": "Accord"}, {**ITEM, "year": "soon"}):  # fmt: skip
        assert normalize(bad, s) is None, bad


def scores(deal=70.0, risk=80.0):
    return SimpleNamespace(deal_score=deal, risk_score=risk)


def test_matching():
    listing = normalize(ITEM, plan_searches([pref()])[0])
    assert matches(pref(), listing, scores())
    assert not matches(pref(min_deal_score=75), listing, scores())
    assert not matches(pref(), listing, scores(deal=None))
    assert not matches(pref(min_risk_score=90), listing, scores())
    assert not matches(pref(price_max=9000), listing, scores())
    assert not matches(pref(year_min=2017), listing, scores())
    assert not matches(pref(mileage_max=50_000), listing, scores())


async def test_apify_runs_are_capped():
    seen = {}

    def handler(req):
        seen["url"], seen["auth"] = str(req.url), req.headers["authorization"]
        return httpx.Response(201, json=[ITEM])

    client = ApifyClient(
        "tok", {"craigslist": "who/actor"}, max_items=10, max_charge_usd=0.1,
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )  # fmt: skip
    assert await client.search("craigslist", "https://x") == [ITEM]
    assert "/v2/acts/who~actor/run-sync-get-dataset-items" in seen["url"]
    assert "maxItems=10" in seen["url"] and "maxTotalChargeUsd=0.1" in seen["url"]
    assert seen["auth"] == "Bearer tok" and "tok" not in seen["url"]


class Prefs:
    def __init__(self, *prefs):
        self.prefs = list(prefs)

    async def active(self, ids=None):
        return [p for p in self.prefs if ids is None or p.id in ids]


class Alerts:
    def __init__(self):
        self.rows: dict[tuple, dict] = {}

    async def create(self, user_id, listing_id, preference_id):
        key = (user_id, listing_id)
        row = self.rows.setdefault(key, {"id": f"a{len(self.rows)}", "sent": False})
        return None if row["sent"] else row["id"]

    async def claim(self, alert_id):
        row = next(r for r in self.rows.values() if r["id"] == alert_id)
        if row["sent"]:
            return None
        row["sent"] = True
        return SimpleNamespace(
            email="a@example.com", title="2016 Honda Civic", price=9500, url=ITEM["url"],
            listing_id="L1", deal_score=70, risk_score=80, monthly_cost=400,
        )  # fmt: skip

    async def release(self, alert_id):
        next(r for r in self.rows.values() if r["id"] == alert_id)["sent"] = False


class Mailer:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def send(self, to, subject, body):
        if self.fail:
            raise OSError("smtp down")
        self.sent.append((to, subject, body))


class Analyzer:
    async def analyze(self, payload, **kw):
        await kw["before_spend"]()
        return SimpleNamespace(cached=False, listing_id="L1", scores=scores())


class Apify:
    async def search(self, platform, url):
        return [ITEM, {"title": "junk"}]


class Failed:
    def __init__(self):
        self.rows = []

    async def record(self, task, args, error):
        self.rows.append((task, error))


class Usage:
    spent = 0.0

    async def spend_since(self, start):
        return self.spent


@pytest.fixture
def ctx(monkeypatch):
    fake = SimpleNamespace(
        prefs=Prefs(pref()), alerts=Alerts(), analyzer=Analyzer(), apify=Apify(), mailer=Mailer(),
        failed=Failed(), usage=Usage(),
        settings=SimpleNamespace(DAILY_LLM_BUDGET_USD=5.0, WEB_URL="http://web"),
    )  # fmt: skip
    monkeypatch.setattr(worker, "_ctx", fake)
    monkeypatch.setattr(worker.celery.conf, "task_always_eager", True)
    return fake


def test_a_beat_tick_ends_in_exactly_one_email_per_new_match(ctx):
    worker.scrape_listings.delay()
    worker.scrape_listings.delay()  # the same car again: no second email
    assert len(ctx.mailer.sent) == 1
    to, subject, body = ctx.mailer.sent[0]
    assert to == "a@example.com" and "2016 Honda Civic" in subject
    assert "http://web/cars/L1" in body and ITEM["url"] in body


def test_email_opt_out_still_records_the_alert(ctx):
    ctx.prefs.prefs = [replace(pref(), notify_email=False)]
    worker.scrape_listings.delay()
    assert len(ctx.alerts.rows) == 1 and ctx.mailer.sent == []


def test_nothing_is_scored_once_the_daily_budget_is_spent(ctx):
    ctx.usage.spent = 5.0
    worker.scrape_listings.delay()
    assert ctx.alerts.rows == {} and ctx.failed.rows == []


def test_a_task_that_keeps_failing_lands_in_failed_jobs_and_can_be_resent(ctx):
    ctx.prefs.prefs = [pref(craigslist_site=None)]  # one search, so one alert to send
    ctx.mailer.fail = True
    worker.scrape_listings.delay()
    assert [name for name, _ in ctx.failed.rows] == ["app.worker.send_alert"]
    assert not any(r["sent"] for r in ctx.alerts.rows.values())  # released for a later run


def test_without_an_apify_token_the_beat_tick_does_nothing(ctx):
    ctx.apify = None
    worker.scrape_listings.delay()
    assert ctx.alerts.rows == {}


async def test_the_worker_context_can_be_built(monkeypatch):
    # The eager tests replace the context, so nothing else would notice a wrong setting name.
    async def create_pool(**kw):
        assert kw["min_size"] <= kw["max_size"]
        return object()

    monkeypatch.setattr(worker.asyncpg, "create_pool", create_pool)
    ctx = await worker.build_context(make_settings(APIFY_TOKEN="t"))
    assert ctx.apify is not None and ctx.analyzer.embeddings is not None
    assert (await worker.build_context(make_settings())).apify is None
