"""Listing -> scorecard. Used by POST /api/v1/analyze and by the proactive-search worker, so both
score a car exactly the same way. All I/O is here; the numbers come from the pure functions in
scoring/."""

import asyncio
import hashlib
import logging
import statistics
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

from app.clients.fuel import FuelClient
from app.clients.nhtsa import NHTSAClient
from app.repositories.embedding_repository import EmbeddingRepository
from app.repositories.listing_repository import ListingRepository
from app.repositories.market_comps_repository import MarketCompsRepository
from app.repositories.reliability_repository import ReliabilityRepository
from app.repositories.scores_repository import ScoreRecord, ScoresRepository
from app.services.complaints import complaint_baseline
from app.services.llm import ExtractionResult, LLMService
from scoring.cost import monthly_cost
from scoring.deal_score import deal_score
from scoring.reliability import reliability_subscore
from scoring.risk_score import risk_score

# NHTSA complaint chunks are negative by construction, so they can't show that a model is
# reliable; only discussion sources may feed the reliability sub-score.
RELIABILITY_SOURCES = ("reddit",)
EP = "/api/v1/analyze"  # llm_usage.endpoint label
LISTING_HOSTS = ("craigslist.org", "cars.com")
CACHE_TTL = timedelta(hours=24)
DEGRADED_TTL = timedelta(hours=6)  # scored without NHTSA data: retry later, not on every call
logger = logging.getLogger(__name__)


async def _degrade(coro, fallback, what: str):
    """An LLM hiccup must not 500 the whole scorecard: log the exception type only (messages can
    carry keys) and fall back so the affected sub-score is excluded."""
    try:
        return await coro
    except Exception as e:
        logger.warning("%s failed (%s); continuing without it", what, type(e).__name__)
        return fallback


class ListingPayload(BaseModel):
    url: str = Field(..., max_length=2000, description="Original listing URL — used to deduplicate")
    platform: Literal["craigslist", "cars_com"]
    title: str = Field(
        ..., max_length=300, description="Full listing title, e.g. '2018 Honda Civic LX'"
    )
    price: float = Field(..., gt=0, le=10_000_000, description="Asking price in USD")
    year: int = Field(..., ge=1900, le=2100, description="Model year")
    make: str = Field(..., max_length=60, description="Manufacturer, e.g. 'Honda'")
    model: str = Field(..., max_length=60, description="Model name, e.g. 'Civic'")
    mileage: int = Field(..., ge=0, le=2_000_000, description="Odometer reading in miles")
    description: str = Field(..., max_length=10_000, description="Full listing description text")
    days_on_market: int = Field(default=0, ge=0, description="Days since listing was posted")
    user_monthly_miles: float = Field(
        default=1200.0, ge=0, le=20_000, description="User's estimated monthly mileage"
    )
    user_age_bracket: str | None = Field(default=None, description="User age bracket, e.g. '25-34'")

    @field_validator("url")
    @classmethod
    def _listing_host(cls, v: str) -> str:
        # Only real listing sites: the URL is stored, hashed and later rendered as a link.
        u = urlparse(v)
        host = u.hostname or ""
        if u.scheme != "https" or not any(
            host == d or host.endswith("." + d) for d in LISTING_HOSTS
        ):
            raise ValueError("url must be an https craigslist.org or cars.com listing")
        return v


@dataclass
class AnalysisResult:
    cached: bool
    listing_id: str
    scores: ScoreRecord


def _fresh(scores: ScoreRecord | None) -> bool:
    if scores is None or scores.scored_at is None:
        return False  # includes a listing whose scoring crashed half way: score it again
    inputs = (scores.score_components_json or {}).get("inputs", {})
    degraded = inputs.get("nhtsa_available") is False
    return datetime.now(UTC) - scores.scored_at < (DEGRADED_TTL if degraded else CACHE_TTL)


@dataclass
class Analyzer:
    listings: ListingRepository
    comps: MarketCompsRepository
    scores: ScoresRepository
    nhtsa: NHTSAClient
    llm: LLMService
    embeddings: EmbeddingRepository
    reliability: ReliabilityRepository
    fuel: FuelClient

    async def analyze(
        self,
        listing: ListingPayload,
        *,
        user_id: str | None = None,
        zip_code: str | None = None,
        before_spend: Callable[[], Awaitable[None]] | None = None,
    ) -> AnalysisResult:
        # --- Cache check ---
        # A URL scored in the last 24h costs nothing: no LLM, no NHTSA, no scoring.
        url_hash = hashlib.sha256(listing.url.encode()).hexdigest()
        existing = await self.listings.get_by_url_hash(url_hash)
        if existing:
            stored = await self.scores.get_by_listing_id(existing.id)
            if _fresh(stored):
                return AnalysisResult(True, existing.id, stored)

        # Budget and quota gates run only here, so cache hits keep working at the cap.
        if before_spend:
            await before_spend()

        # --- Parallel I/O ---
        (
            features,
            complaint_count,
            recalls,
            comp_set,
            complaint_avg,
            mpg,
            gas,
        ) = await asyncio.gather(
            _degrade(
                self.llm.extract_features(listing.description, endpoint=EP, user_id=user_id),
                ExtractionResult(),
                "feature extraction",
            ),
            self.nhtsa.get_complaint_count(listing.make, listing.model, listing.year),
            self.nhtsa.get_recalls(listing.make, listing.model, listing.year),
            self.comps.get_comp_set(
                listing.make,
                listing.model,
                listing.year,
                exclude_listing_id=existing.id if existing else None,
            ),
            complaint_baseline(self.nhtsa, listing.make, listing.model, listing.year),
            self.fuel.mpg(listing.make, listing.model, listing.year),
            self.fuel.gas_price(zip_code),
        )
        signals = await _degrade(
            self._reliability_signals(listing, user_id), None, "reliability signals"
        )
        reliability = (
            reliability_subscore(signals, complaint_count or 0) if signals is not None else None
        )
        specs = await self.nhtsa.decode_vin(features.vin) if features.vin else None

        record = await self.listings.create(
            url=listing.url,
            platform=listing.platform,
            title=listing.title,
            price=listing.price,
            year=listing.year,
            make=listing.make,
            model=listing.model,
            mileage=listing.mileage,
            description=listing.description,
        )

        # --- Compute scores (pure functions) ---
        prices = comp_set.prices
        deal = deal_score(
            listing_price=listing.price,
            local_comps=prices,
            national_comps=prices,  # comps carry no location, so both terms use one list
            days_on_market=listing.days_on_market,
            listing_mileage=listing.mileage,
            ymm_avg_mileage=statistics.mean(comp_set.mileages) if comp_set.mileages else 0.0,
        )
        risk = risk_score(
            open_recall_count=recalls.open_recall_count,
            closed_recall_count=recalls.closed_recall_count,
            complaint_count=complaint_count or 0,
            # No baseline excludes the complaint sub-score. A failed lookup must do the same,
            # or "NHTSA was down" would read as "no complaints, perfect record".
            ymm_avg_complaint_count=None if complaint_count is None else complaint_avg,
            owner_count=features.owner_count,
            owner_count_confidence=features.owner_count_confidence,
            accident_mentioned=features.accident_mentioned,
            accident_confidence=features.accident_confidence,
            rag_reliability_score=reliability,
        )
        cost = monthly_cost(
            listing_price=listing.price,
            epa_combined_mpg=mpg,
            vehicle_year=listing.year,
            vehicle_class=specs.vehicle_class if specs else None,
            make=listing.make,
            model=listing.model,
            user_monthly_miles=listing.user_monthly_miles,
            user_age_bracket=listing.user_age_bracket,
            gas_price=gas,
        )

        # Every sub-score is stored so /explain and the copilot never re-score.
        components = {
            "deal": {
                "score": deal.score,
                "low_confidence": deal.low_confidence,
                "local_sub": deal.local_sub,
                "national_sub": deal.national_sub,
                "dom_sub": deal.dom_sub,
                "mileage_sub": deal.mileage_sub,
            },
            "risk": {
                "score": risk.score,
                "recall_sub": risk.recall_sub,
                "complaint_sub": risk.complaint_sub,
                "owner_sub": risk.owner_sub,
                "accident_sub": risk.accident_sub,
                "rag_sub": risk.rag_sub,
                "excluded": risk.excluded,
            },
            "cost": {
                "total": cost.total,
                "loan_payment": cost.loan_payment,
                "fuel_cost": cost.fuel_cost,
                "insurance_monthly": cost.insurance_monthly,
                "maintenance_monthly": cost.maintenance_monthly,
                "depreciation_monthly": cost.depreciation_monthly,
            },
            "inputs": {
                "comp_count": len(prices),
                "comps_nearby_years": comp_set.nearby,
                "comp_years": comp_set.years_used,
                "complaint_baseline": complaint_avg,
                "open_recall_count": recalls.open_recall_count,
                "complaint_count": complaint_count or 0,
                "nhtsa_available": complaint_count is not None and recalls.data_available,
                "vin_decoded": specs is not None and specs.decoded,
                "mpg": mpg,
                "gas_price": gas,
                "vehicle_class": specs.vehicle_class if specs else None,
            },
        }
        stored = await self.scores.create(
            listing_id=record.id,
            deal_score=deal.score,
            risk_score=risk.score,
            monthly_cost=cost.total,
            score_components_json=components,
        )
        # The listing now feeds Deal Score for later listings of the same year/make/model.
        await self.comps.add_from_listing(
            record.id, listing.make, listing.model, listing.year, listing.price, listing.mileage
        )
        return AnalysisResult(False, record.id, stored)

    async def _reliability_signals(self, listing: ListingPayload, user_id: str | None):
        # Signals depend on the corpus, not the listing, so they're cached per make/model/year.
        signals = await self.reliability.get(listing.make, listing.model, listing.year)
        if signals is not None:
            return signals
        # The query front-loads YMM because corpus chunks do too (much better similarity).
        query = await self.llm.embed(
            f"{listing.year} {listing.make} {listing.model} reliability problems issues",
            endpoint=EP,
            user_id=user_id,
        )
        chunks = await self.embeddings.search(
            make=listing.make,
            model=listing.model,
            year=listing.year,
            query_embedding=query,
            sources=RELIABILITY_SOURCES,
        )
        if not chunks:
            return None  # nothing reliable for this car: the sub-score's weight is redistributed
        signals = await self.llm.extract_reliability_signals(
            chunks, listing.make, listing.model, listing.year, endpoint=EP, user_id=user_id
        )
        if signals is not None:
            await self.reliability.put(listing.make, listing.model, listing.year, signals)
        return signals
