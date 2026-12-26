"""The analysis pipeline shared by POST /analyze and the proactive-search worker. Fakes only."""

from datetime import UTC, datetime, timedelta

import pytest

from app.clients.nhtsa import VinReport
from app.repositories.listing_repository import ListingRecord
from app.repositories.market_comps_repository import build_comp_set
from app.repositories.scores_repository import ScoreRecord
from app.services.analysis import Analyzer, ListingPayload
from app.services.llm import ExtractionResult

PAYLOAD = ListingPayload(
    url="https://sfbay.craigslist.org/1.html", platform="craigslist", title="2015 Honda Civic", price=9000,
    year=2015, make="Honda", model="Civic", mileage=80_000, description="one owner",
)  # fmt: skip


class Listings:
    def __init__(self):
        self.rows: dict[str, ListingRecord] = {}

    async def get_by_url_hash(self, h):
        return self.rows.get(h)

    async def create(self, **kw):
        import hashlib

        h = hashlib.sha256(kw["url"].encode()).hexdigest()
        rec = ListingRecord(
            id="L1", url_hash=h, seller_info=None, status="active", scraped_at=None, **kw
        )
        self.rows[h] = rec
        return rec


class Scores:
    def __init__(self):
        self.row: ScoreRecord | None = None

    async def get_by_listing_id(self, _):
        return self.row

    async def create(self, listing_id, deal_score, risk_score, monthly_cost, score_components_json):
        self.row = ScoreRecord(
            id="S", listing_id=listing_id, deal_score=deal_score, risk_score=risk_score,
            monthly_cost=monthly_cost, score_components_json=score_components_json,
            scored_at=datetime.now(UTC),
        )  # fmt: skip
        return self.row


class Comps:
    added = 0

    async def get_comp_set(self, *a, **kw):
        return build_comp_set(
            [
                {"year": 2015, "price": p, "mileage_bucket": 80_000}
                for p in range(8000, 13000, 1000)
            ],
            2015,
        )

    async def add_from_listing(self, *a):
        self.added += 1


class NHTSA:
    def __init__(self, complaints=10, recalls_ok=True):
        self.complaints, self.recalls_ok = complaints, recalls_ok

    async def get_complaint_count(self, make, model, year):
        return self.complaints if year == 2015 else 20

    async def get_recalls(self, make, model, year):
        return VinReport(vin_or_ymm="x", data_available=self.recalls_ok)


class LLM:
    calls = 0

    async def extract_features(self, text, **kw):
        self.calls += 1
        return ExtractionResult()

    async def embed(self, text, **kw):
        return [0.0]


class Nothing:
    async def get(self, *a):
        return None

    async def search(self, **kw):
        return []


class Fuel:
    async def mpg(self, *a):
        return 32.0

    async def gas_price(self, zip_code):
        return 5.0 if zip_code == "94568" else 3.0


def analyzer(**over):
    deps = dict(
        listings=Listings(), comps=Comps(), scores=Scores(), nhtsa=NHTSA(), llm=LLM(),
        embeddings=Nothing(), reliability=Nothing(), fuel=Fuel(),
    )  # fmt: skip
    deps.update(over)
    return Analyzer(**deps)


async def test_fresh_listing_is_scored_and_becomes_a_comp():
    a = analyzer()
    result = await a.analyze(PAYLOAD, user_id="u")
    assert result.cached is False and result.scores.deal_score is not None
    assert result.scores.score_components_json["inputs"]["nhtsa_available"] is True
    assert a.comps.added == 1


async def test_cached_for_24_hours_then_rescored():
    a = analyzer()
    await a.analyze(PAYLOAD)
    assert (await a.analyze(PAYLOAD)).cached is True
    assert a.llm.calls == 1
    a.scores.row.scored_at = datetime.now(UTC) - timedelta(hours=25)
    assert (await a.analyze(PAYLOAD)).cached is False
    assert a.llm.calls == 2


async def test_a_listing_saved_without_scores_is_scored_rather_than_returned_empty():
    # A crash between the two inserts used to leave the URL cached as "no scores" forever.
    a = analyzer()
    await a.analyze(PAYLOAD)
    a.scores.row = None
    assert (await a.analyze(PAYLOAD)).scores.deal_score is not None


async def test_failed_nhtsa_complaints_are_not_read_as_a_clean_record():
    a = analyzer(nhtsa=NHTSA(complaints=None))
    c = (await a.analyze(PAYLOAD)).scores.score_components_json
    assert c["risk"]["complaint_sub"] is None and "complaint" in c["risk"]["excluded"]
    assert c["inputs"]["nhtsa_available"] is False
    # Degraded scorecards are served for 6h (not retried every call): an NHTSA outage must not
    # re-spend LLM money on every listing. After that they are rescored.
    assert (await a.analyze(PAYLOAD)).cached is True
    a.scores.row.scored_at = datetime.now(UTC) - timedelta(hours=7)
    assert (await a.analyze(PAYLOAD)).cached is False


async def test_failed_recall_lookup_is_flagged():
    c = (
        await analyzer(nhtsa=NHTSA(recalls_ok=False)).analyze(PAYLOAD)
    ).scores.score_components_json
    assert c["inputs"]["nhtsa_available"] is False


async def test_fuel_cost_uses_local_gas_price():
    local = (await analyzer().analyze(PAYLOAD, zip_code="94568")).scores.score_components_json[
        "cost"
    ]
    other = (await analyzer().analyze(PAYLOAD)).scores.score_components_json["cost"]
    assert local["fuel_cost"] == pytest.approx(other["fuel_cost"] * 5 / 3, abs=0.02)


async def test_budget_is_only_checked_when_money_is_about_to_be_spent():
    class Broke(Exception):
        pass

    async def gate():
        raise Broke

    a = analyzer()
    await a.analyze(PAYLOAD)
    assert (await a.analyze(PAYLOAD, before_spend=gate)).cached is True
    a.scores.row = None
    with pytest.raises(Broke):
        await a.analyze(PAYLOAD, before_spend=gate)


async def test_llm_failures_degrade_instead_of_failing_the_analysis():
    class Down(LLM):
        async def extract_features(self, text, **kw):
            raise RuntimeError("boom sk-secret")

        async def embed(self, text, **kw):
            raise RuntimeError("boom")

    a = analyzer(llm=Down())
    c = (await a.analyze(PAYLOAD)).scores.score_components_json
    assert c["risk"]["rag_sub"] is None and c["risk"]["owner_sub"] is None


@pytest.mark.parametrize(
    "bad",
    [
        {"url": "https://evil.test/1"},
        {"url": "https://evilcraigslist.org/1"},
        {"url": "http://sfbay.craigslist.org/1"},
        {"platform": "ebay"},
        {"title": "t" * 301},
        {"make": "m" * 61},
        {"description": "d" * 10_001},
        {"url": "https://www.cars.com/" + "a" * 2000},
        {"user_monthly_miles": -1},
        {"user_monthly_miles": 20_001},
        {"mileage": 10**9},
        {"price": 1e12},
    ],
)
def test_listing_payload_rejects_unbounded_or_foreign_input(bad):
    with pytest.raises(ValueError):
        ListingPayload(**{**PAYLOAD.model_dump(), **bad})


def test_listing_payload_accepts_real_hosts():
    ListingPayload(**{**PAYLOAD.model_dump(), "url": "https://www.cars.com/vehicledetail/x/"})


def test_copilot_listing_parser_text_is_bounded():
    from app.services.copilot_tools import TextArgs

    with pytest.raises(ValueError):
        TextArgs(text="x" * 10_001)
