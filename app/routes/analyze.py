import hashlib
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from app.repositories.listing_repository import ListingRepository
from app.dependencies import get_listing_repo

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
async def analyze_listing(
    listing: ListingPayload,
    repo: ListingRepository = Depends(get_listing_repo),
):
    url_hash = hashlib.sha256(listing.url.encode()).hexdigest()

    existing = await repo.get_by_url_hash(url_hash)
    if existing:
        return {
            "cached": True,
            "listing_id": existing.id,
            "scores": {"deal_score": None, "risk_score": None, "true_monthly_cost": None},
        }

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
    return {
        "cached": False,
        "listing_id": record.id,
        "scores": {"deal_score": None, "risk_score": None, "true_monthly_cost": None},
    }
