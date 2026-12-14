from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.dependencies import (
    get_current_user_id,
    get_listing_repo,
    get_saved_repo,
    get_scores_repo,
)
from app.repositories.listing_repository import ListingRepository
from app.repositories.saved_listings_repository import SavedListingsRepository
from app.repositories.scores_repository import ScoresRepository
from app.services.score_text import EXPLAIN_VERSION

router = APIRouter()


class Scorecard(BaseModel):
    deal_score: float | None
    risk_score: float | None
    monthly_cost: float | None


class ListingResponse(BaseModel):
    id: str
    platform: str
    title: str
    price: float
    year: int
    make: str
    model: str
    mileage: int
    description: str
    status: str | None
    url: str | None  # None for listings analysed before the URL was stored
    saved: bool  # whether the calling user has saved this listing
    scores: Scorecard | None  # None until /analyze has scored it
    score_components: dict | None
    explanation: dict | None  # cached /explain narrative, if one was generated


@router.get("/api/v1/listings/{listing_id}", response_model=ListingResponse)
async def get_listing(
    listing_id: str,
    user_id: str = Depends(get_current_user_id),
    repo: ListingRepository = Depends(get_listing_repo),
    scores_repo: ScoresRepository = Depends(get_scores_repo),
    saved_repo: SavedListingsRepository = Depends(get_saved_repo),
):
    listing = await repo.get_by_id(listing_id)
    if listing is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Listing not found")
    s = await scores_repo.get_by_listing_id(listing_id)
    return ListingResponse(
        **{k: getattr(listing, k) for k in ListingResponse.model_fields if hasattr(listing, k)},
        saved=await saved_repo.exists(user_id, listing_id),
        scores=Scorecard(
            deal_score=s.deal_score, risk_score=s.risk_score, monthly_cost=s.monthly_cost
        )
        if s
        else None,
        score_components=s.score_components_json if s else None,
        explanation=s.explain_json
        if s and (s.explain_json or {}).get("v") == EXPLAIN_VERSION
        else None,
    )
