import base64
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.dependencies import (
    get_copilot_repo,
    get_current_user_id,
    get_feedback_repo,
    get_listing_repo,
    get_llm_service,
    get_market_comps_repo,
    get_saved_repo,
    get_scores_repo,
    require_llm_budget,
    require_quota,
)
from app.repositories.copilot_repository import CopilotRepository
from app.repositories.feedback_repository import FeedbackRepository
from app.repositories.listing_repository import ListingRepository
from app.repositories.market_comps_repository import MarketCompsRepository
from app.repositories.saved_listings_repository import SavedListingsRepository
from app.repositories.scores_repository import ScoresRepository
from app.services import listing_actions
from app.services.llm import LLMService

router = APIRouter()


async def _listing_or_404(repo: ListingRepository, listing_id: str):
    listing = await repo.get_by_id(listing_id)
    if listing is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Listing not found")
    return listing


# --- compare ----------------------------------------------------------------


class CompareRequest(BaseModel):
    listing_ids: list[str] = Field(min_length=2, max_length=2)


class CompareResponse(BaseModel):
    a: dict
    b: dict
    narrative: str


@router.post(
    "/api/v1/compare",
    response_model=CompareResponse,
    dependencies=[Depends(require_llm_budget), Depends(require_quota("comparisons"))],
)
async def compare(
    body: CompareRequest,
    user_id: str = Depends(get_current_user_id),
    listing_repo: ListingRepository = Depends(get_listing_repo),
    scores_repo: ScoresRepository = Depends(get_scores_repo),
    llm: LLMService = Depends(get_llm_service),
):
    a, b = [await _listing_or_404(listing_repo, i) for i in body.listing_ids]
    data = listing_actions.comparison_data(
        a, await scores_repo.get_by_listing_id(a.id), b, await scores_repo.get_by_listing_id(b.id)
    )
    narrative = await listing_actions.compare_narrative(llm, data, user_id=user_id)
    return CompareResponse(**data, narrative=narrative)


# --- seller draft -----------------------------------------------------------


class SellerDraftRequest(BaseModel):
    goal: str = Field(default="", max_length=500)


class SellerDraft(BaseModel):
    channel: Literal["mailto", "text"]  # craigslist -> mailto link, cars.com -> copyable text
    subject: str
    body: str
    mailto_url: str | None
    counter_offer: int | None  # set only when Deal Score < 60 and market data exists
    market_avg: int | None
    asks_for_vin: bool


@router.post(
    "/api/v1/seller-draft/{listing_id}",
    response_model=SellerDraft,
    dependencies=[Depends(require_llm_budget), Depends(require_quota("drafts"))],
)
async def seller_draft(
    listing_id: str,
    body: SellerDraftRequest | None = None,
    user_id: str = Depends(get_current_user_id),
    listing_repo: ListingRepository = Depends(get_listing_repo),
    scores_repo: ScoresRepository = Depends(get_scores_repo),
    comps_repo: MarketCompsRepository = Depends(get_market_comps_repo),
    llm: LLMService = Depends(get_llm_service),
):
    listing = await _listing_or_404(listing_repo, listing_id)
    comp_set = await comps_repo.get_comp_set(listing.make, listing.model, listing.year)
    draft = await listing_actions.draft_seller_message(
        llm,
        listing,
        await scores_repo.get_by_listing_id(listing_id),
        comp_set.prices,
        goal=body.goal if body else "",
        user_id=user_id,
    )
    return SellerDraft(**draft)


# --- feedback ---------------------------------------------------------------


class FeedbackRequest(BaseModel):
    copilot_turn_id: str
    rating: Literal[-1, 1]
    comment: str | None = Field(default=None, max_length=1000)


@router.post("/api/v1/feedback", status_code=status.HTTP_204_NO_CONTENT)
async def feedback(
    body: FeedbackRequest,
    user_id: str = Depends(get_current_user_id),
    copilot_repo: CopilotRepository = Depends(get_copilot_repo),
    feedback_repo: FeedbackRepository = Depends(get_feedback_repo),
):
    # Only the turn's owner may rate it; this also yields the listing_id for the row.
    listing_id = await copilot_repo.get_listing_id(user_id, body.copilot_turn_id)
    if listing_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Turn not found")
    await feedback_repo.upsert(user_id, listing_id, body.copilot_turn_id, body.rating, body.comment)


# --- save / dashboard -------------------------------------------------------


@router.put("/api/v1/listings/{listing_id}/save", status_code=status.HTTP_204_NO_CONTENT)
async def save_listing(
    listing_id: str,
    user_id: str = Depends(get_current_user_id),
    listing_repo: ListingRepository = Depends(get_listing_repo),
    saved_repo: SavedListingsRepository = Depends(get_saved_repo),
):
    await _listing_or_404(listing_repo, listing_id)
    await saved_repo.save(user_id, listing_id)


@router.delete("/api/v1/listings/{listing_id}/save", status_code=status.HTTP_204_NO_CONTENT)
async def unsave_listing(
    listing_id: str,
    user_id: str = Depends(get_current_user_id),
    saved_repo: SavedListingsRepository = Depends(get_saved_repo),
):
    await saved_repo.unsave(user_id, listing_id)


class DashboardItem(BaseModel):
    id: str
    platform: str
    title: str
    price: float
    year: int
    make: str
    model: str
    mileage: int
    url: str | None = None
    deal_score: float | None
    risk_score: float | None
    monthly_cost: float | None
    saved_at: datetime


class DashboardPage(BaseModel):
    items: list[DashboardItem]
    next_cursor: str | None


def _encode(saved_at: datetime, listing_id: str) -> str:
    return base64.urlsafe_b64encode(f"{saved_at.isoformat()}|{listing_id}".encode()).decode()


def _decode(cursor: str) -> tuple[datetime, str]:
    try:
        ts, listing_id = base64.urlsafe_b64decode(cursor).decode().split("|")
        return datetime.fromisoformat(ts), listing_id
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Bad cursor") from None


@router.get("/api/v1/dashboard/listings", response_model=DashboardPage)
async def dashboard_listings(
    limit: int = Query(20, ge=1, le=50),
    cursor: str | None = None,
    user_id: str = Depends(get_current_user_id),
    saved_repo: SavedListingsRepository = Depends(get_saved_repo),
):
    # Fetch one extra row: its presence tells us there is a next page, without a COUNT.
    rows = await saved_repo.page(user_id, limit + 1, _decode(cursor) if cursor else None)
    page = rows[:limit]
    items = [DashboardItem(**{**r, "id": str(r["id"])}) for r in page]
    more = len(rows) > limit
    return DashboardPage(
        items=items,
        next_cursor=_encode(page[-1]["saved_at"], str(page[-1]["id"])) if more else None,
    )
