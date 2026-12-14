from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.dependencies import (
    get_analyzer,
    get_current_user_id,
    get_user_repo,
    require_llm_budget,
    use_quota,
)
from app.limiter import ANALYZE_LIMIT, limiter
from app.repositories.user_repository import UserRepository
from app.routes.listings import Scorecard
from app.services.analysis import Analyzer, ListingPayload

router = APIRouter()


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
    analyzer: Analyzer = Depends(get_analyzer),
    users: UserRepository = Depends(get_user_repo),
):
    async def gate():
        await require_llm_budget(request)
        await use_quota(request, "analyses", user_id)  # only uncached analyses count

    profile = await users.get_by_user_id(user_id)  # the ZIP picks the local gas price
    result = await analyzer.analyze(
        listing, user_id=user_id, zip_code=profile.zip_code if profile else None, before_spend=gate
    )
    s = result.scores
    body = {
        "cached": result.cached,
        "listing_id": result.listing_id,
        "scores": {
            "deal_score": s.deal_score,
            "risk_score": s.risk_score,
            "monthly_cost": s.monthly_cost,
        },
    }
    if not result.cached:
        body["score_components"] = s.score_components_json
    return body
