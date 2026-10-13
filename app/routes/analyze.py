import asyncio
import hashlib
import statistics

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.clients.nhtsa import NHTSAClient
from app.dependencies import (
    get_current_user_id,
    get_embedding_repo,
    get_listing_repo,
    get_llm_service,
    get_market_comps_repo,
    get_nhtsa_client,
    get_reliability_repo,
    get_scores_repo,
    require_llm_budget,
)
from app.limiter import ANALYZE_LIMIT, limiter
from app.repositories.embedding_repository import EmbeddingRepository
from app.repositories.listing_repository import ListingRepository
from app.repositories.market_comps_repository import MarketCompsRepository
from app.repositories.reliability_repository import ReliabilityRepository
from app.repositories.scores_repository import ScoresRepository
from app.routes.listings import Scorecard
from app.services.llm import LLMService
from scoring.cost import monthly_cost
from scoring.deal_score import deal_score
from scoring.reliability import reliability_subscore
from scoring.risk_score import risk_score

router = APIRouter()
EP = "/api/v1/analyze"  # llm_usage.endpoint label

# ---------------------------------------------------------------------------
# YMM average complaint counts — used to normalise the NHTSA complaint
# sub-score in risk_score(). Popular models get thousands of complaints
# purely from volume; normalising against the YMM average corrects for that.
# v2 will compute this from real NHTSA data aggregated over time.
# ---------------------------------------------------------------------------
YMM_AVG_COMPLAINTS: dict[tuple[str, str], float] = {
    ("Honda", "Civic"): 45.0,
    ("Toyota", "Camry"): 60.0,
    ("Ford", "F-150"): 120.0,
    ("Chevrolet", "Silverado 1500"): 90.0,
    ("Honda", "Accord"): 55.0,
    ("Toyota", "Corolla"): 40.0,
    ("Nissan", "Altima"): 70.0,
    ("Chevrolet", "Corvette"): 25.0,
}
YMM_AVG_COMPLAINTS_DEFAULT = 50.0

# EPA combined MPG by (make, model) — used for fuel cost estimate.
# v2 will call fueleconomy.gov API keyed on VIN or YMM.
EPA_MPG: dict[tuple[str, str], float] = {
    ("Honda", "Civic"): 32.0,
    ("Toyota", "Camry"): 32.0,
    ("Ford", "F-150"): 20.0,
    ("Chevrolet", "Silverado 1500"): 18.0,
    ("Honda", "Accord"): 30.0,
    ("Toyota", "Corolla"): 34.0,
    ("Nissan", "Altima"): 28.0,
    ("Chevrolet", "Corvette"): 19.0,
}
EPA_MPG_DEFAULT = 25.0


class ListingPayload(BaseModel):
    url: str = Field(..., description="Original listing URL — used to deduplicate")
    platform: str = Field(..., description="'craigslist' or 'cars_com'")
    title: str = Field(..., description="Full listing title, e.g. '2018 Honda Civic LX'")
    price: float = Field(..., gt=0, description="Asking price in USD")
    year: int = Field(..., ge=1900, le=2100, description="Model year")
    make: str = Field(..., description="Manufacturer, e.g. 'Honda'")
    model: str = Field(..., description="Model name, e.g. 'Civic'")
    mileage: int = Field(..., ge=0, description="Odometer reading in miles")
    description: str = Field(..., description="Full listing description text")
    days_on_market: int = Field(default=0, ge=0, description="Days since listing was posted")
    user_monthly_miles: float = Field(
        default=1200.0, description="User's estimated monthly mileage"
    )
    user_age_bracket: str | None = Field(default=None, description="User age bracket, e.g. '25-34'")


class AnalyzeResponse(BaseModel):
    cached: bool
    listing_id: str
    scores: Scorecard
    # Only present on a fresh analysis; a cache hit returns just the scores.
    score_components: dict | None = None


@router.post("/api/v1/analyze", response_model=AnalyzeResponse, response_model_exclude_unset=True)
@limiter.limit(ANALYZE_LIMIT)
async def analyze_listing(
    request: Request,
    listing: ListingPayload,
    user_id: str = Depends(get_current_user_id),
    repo: ListingRepository = Depends(get_listing_repo),
    comps_repo: MarketCompsRepository = Depends(get_market_comps_repo),
    scores_repo: ScoresRepository = Depends(get_scores_repo),
    nhtsa: NHTSAClient = Depends(get_nhtsa_client),
    llm: LLMService = Depends(get_llm_service),
    embedding_repo: EmbeddingRepository = Depends(get_embedding_repo),
    reliability_repo: ReliabilityRepository = Depends(get_reliability_repo),
):
    # --- Cache check ---
    # If this URL was already analyzed, look up the stored scores and return
    # immediately — no LLM call, no NHTSA call, no scoring computation.
    url_hash = hashlib.sha256(listing.url.encode()).hexdigest()
    existing = await repo.get_by_url_hash(url_hash)
    if existing:
        stored_scores = await scores_repo.get_by_listing_id(existing.id)
        return {
            "cached": True,
            "listing_id": existing.id,
            "scores": _format_scores(stored_scores),
        }

    # --- Budget gate ---
    # After the cache check: a cache hit costs nothing, so it keeps working at the cap.
    await require_llm_budget(request)

    # --- Parallel I/O ---
    # llm.embed() runs alongside the NHTSA calls and market comps fetch —
    # all five are independent, so they fan out simultaneously.
    # The query text front-loads YMM ("2019 Honda Civic reliability…") because
    # NHTSA chunks also start with YMM, which dramatically improves cosine
    # similarity vs a generic query like "transmission failure".
    features, complaints, vin_report, comps, query_embedding = await asyncio.gather(
        llm.extract_features(listing.description, endpoint=EP, user_id=user_id),
        nhtsa.get_complaints(listing.make, listing.model, listing.year),
        nhtsa.get_recalls(listing.make, listing.model, listing.year),
        comps_repo.get_comps(listing.make, listing.model, listing.year),
        llm.embed(
            f"{listing.year} {listing.make} {listing.model} reliability problems issues",
            endpoint=EP,
            user_id=user_id,
        ),
    )

    # --- RAG reliability lookup (sequential — depends on query_embedding) ---
    # EmbeddingRepository.search() applies a metadata pre-filter (make/model/year)
    # before the vector scan, so we never surface complaints about a different car.
    # If the top chunk's similarity is below the similarity threshold, search() returns [] — meaning
    # the corpus has no reliable data for this YMM. In that case rag_reliability_score
    # stays None and risk_score() redistributes its 25% weight to the other sub-scores.
    # Signals depend on the corpus, not the listing, so they're cached per make/model/year.
    signals = await reliability_repo.get(listing.make, listing.model, listing.year)
    if signals is None:
        rag_chunks = await embedding_repo.search(
            make=listing.make,
            model=listing.model,
            year=listing.year,
            query_embedding=query_embedding,
        )
        if rag_chunks:
            signals = await llm.extract_reliability_signals(
                rag_chunks, listing.make, listing.model, listing.year, endpoint=EP, user_id=user_id
            )
            if signals is not None:
                await reliability_repo.put(listing.make, listing.model, listing.year, signals)
    rag_reliability_score = (
        reliability_subscore(signals, len(complaints)) if signals is not None else None
    )

    # --- VIN decode (sequential — depends on features.vin) ---
    vehicle_specs = None
    if features.vin:
        vehicle_specs = await nhtsa.decode_vin(features.vin)

    # --- Persist the listing ---
    record = await repo.create(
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

    # --- Compute scores ---
    # All three scoring functions are pure Python — no I/O, no LLM.
    # They run synchronously in under 1ms total.
    comp_prices = [float(c.price) for c in comps]
    ymm_avg_price = statistics.mean(comp_prices) if comp_prices else 0.0
    ymm_avg_mileage = (
        statistics.mean([c.mileage_bucket for c in comps if c.mileage_bucket]) if comps else 0.0
    )

    deal = deal_score(
        listing_price=listing.price,
        local_comps=comp_prices,
        national_comps=comp_prices,  # v1: no geo separation yet; same list for both
        days_on_market=listing.days_on_market,
        listing_mileage=listing.mileage,
        ymm_avg_mileage=ymm_avg_mileage,
        ymm_avg_price=ymm_avg_price,
    )

    ymm_avg_complaints = YMM_AVG_COMPLAINTS.get(
        (listing.make, listing.model), YMM_AVG_COMPLAINTS_DEFAULT
    )
    risk = risk_score(
        open_recall_count=vin_report.open_recall_count,
        closed_recall_count=vin_report.closed_recall_count,
        complaint_count=len(complaints),
        ymm_avg_complaint_count=ymm_avg_complaints,
        owner_count=features.owner_count,
        owner_count_confidence=features.owner_count_confidence,
        accident_mentioned=features.accident_mentioned,
        accident_confidence=features.accident_confidence,
        rag_reliability_score=rag_reliability_score,
    )

    vehicle_class = vehicle_specs.vehicle_class if vehicle_specs else None
    epa_mpg = EPA_MPG.get((listing.make, listing.model), EPA_MPG_DEFAULT)
    cost = monthly_cost(
        listing_price=listing.price,
        epa_combined_mpg=epa_mpg,
        vehicle_year=listing.year,
        vehicle_class=vehicle_class,
        make=listing.make,
        model=listing.model,
        user_monthly_miles=listing.user_monthly_miles,
        user_age_bracket=listing.user_age_bracket,
    )

    # --- Persist scores ---
    # score_components_json stores all sub-scores so the explain endpoint
    # can generate a narrative without re-running the scoring engine.
    # It also lets us audit scoring decisions after the fact.
    score_components = {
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
            "comp_count": len(comps),
            "open_recall_count": vin_report.open_recall_count,
            "complaint_count": len(complaints),
            "vin_decoded": vehicle_specs is not None and vehicle_specs.decoded,
        },
    }

    score_record = await scores_repo.create(
        listing_id=record.id,
        deal_score=deal.score,
        risk_score=risk.score,
        monthly_cost=cost.total,
        score_components_json=score_components,
    )

    # The listing now feeds Deal Score for later listings of the same year/make/model.
    await comps_repo.add_from_listing(
        record.id, listing.make, listing.model, listing.year, listing.price, listing.mileage
    )

    return {
        "cached": False,
        "listing_id": record.id,
        "scores": _format_scores(score_record),
        "score_components": score_components,
    }


def _format_scores(score_record) -> dict:
    if score_record is None:
        return {"deal_score": None, "risk_score": None, "monthly_cost": None}
    return {
        "deal_score": score_record.deal_score,
        "risk_score": score_record.risk_score,
        "monthly_cost": score_record.monthly_cost,
    }
