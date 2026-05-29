import asyncio
import hashlib
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from app.clients.nhtsa import NHTSAClient
from app.services.llm import LLMService
from app.repositories.listing_repository import ListingRepository
from app.repositories.market_comps_repository import MarketCompsRepository
from app.dependencies import (
    get_listing_repo,
    get_market_comps_repo,
    get_nhtsa_client,
    get_llm_service,
)
from app.limiter import limiter

router = APIRouter()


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


@router.post("/api/v1/analyze")
@limiter.limit("10/hour")
async def analyze_listing(
    request: Request,
    listing: ListingPayload,
    repo: ListingRepository = Depends(get_listing_repo),
    comps_repo: MarketCompsRepository = Depends(get_market_comps_repo),
    nhtsa: NHTSAClient = Depends(get_nhtsa_client),
    llm: LLMService = Depends(get_llm_service),
):
    # --- Cache check ---
    # Hash the URL to get a stable, fixed-length key.
    # If this listing was already analyzed, return the stored result immediately.
    url_hash = hashlib.sha256(listing.url.encode()).hexdigest()
    existing = await repo.get_by_url_hash(url_hash)
    if existing:
        return {"cached": True, "listing_id": existing.id}

    # --- Parallel I/O ---
    # asyncio.gather fires all three coroutines at the same time and waits
    # for all to finish. Total wall time ≈ slowest of the three, not the sum.
    # LLM extraction (~500ms), NHTSA complaints (~200ms), NHTSA recalls (~200ms),
    # and DB comps query (~50ms) run concurrently instead of sequentially (~950ms).
    features, complaints, vin_report, comps = await asyncio.gather(
        llm.extract_features(listing.description),
        nhtsa.get_complaints(listing.make, listing.model, listing.year),
        nhtsa.get_recalls(listing.make, listing.model, listing.year),
        comps_repo.get_comps(listing.make, listing.model, listing.year),
    )   

    # --- VIN decode (sequential, only if LLM found a VIN) ---
    # This runs AFTER gather because it depends on features.vin.
    # If no VIN was extracted, we skip the NHTSA vPIC call entirely.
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

    # --- Return raw data ---
    # No scoring yet — Phase 1.4 checkpoint just needs raw data flowing end-to-end.
    # The scoring engine (Deal Score, Risk Score, True Monthly Cost) comes next.
    return {
        "cached": False,
        "listing_id": record.id,
        "extracted": {
            "vin": features.vin,
            "owner_count": features.owner_count,
            "owner_count_confidence": features.owner_count_confidence,
            "accident_mentioned": features.accident_mentioned,
            "accident_confidence": features.accident_confidence,
            "year": features.year,
            "make": features.make,
            "model": features.model,
        },
        "vehicle_specs": (
            {
                "year": vehicle_specs.year,
                "make": vehicle_specs.make,
                "model": vehicle_specs.model,
                "trim": vehicle_specs.trim,
                "engine": vehicle_specs.engine,
                "transmission": vehicle_specs.transmission,
                "vehicle_class": vehicle_specs.vehicle_class,
                "decoded": vehicle_specs.decoded,
            }
            if vehicle_specs
            else None
        ),
        "nhtsa": {
            "open_recall_count": vin_report.open_recall_count,
            "closed_recall_count": vin_report.closed_recall_count,
            "complaint_count": len(complaints),
            "data_available": vin_report.data_available,
        },
        "market_comps": {
            "count": len(comps),
            "prices": [c.price for c in comps],
        },
    }
