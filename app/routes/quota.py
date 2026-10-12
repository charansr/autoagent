from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from limits import parse
from pydantic import BaseModel

from app.dependencies import _utcnow, get_current_user_id
from app.limiter import ANALYZE_LIMIT, limiter
from app.routes.analyze import analyze_listing

router = APIRouter()


class QuotaResponse(BaseModel):
    analyze_limit: int  # per-IP /analyze calls allowed per window
    analyze_remaining: int
    analyze_resets_at: datetime | None  # None while the IP's window is untouched
    spend_today_usd: float
    daily_budget_usd: float


@router.get("/api/v1/quota", response_model=QuotaResponse)
async def get_quota(request: Request, _user_id: str = Depends(get_current_user_id)):
    item = parse(ANALYZE_LIMIT)
    # Same (key, scope) slowapi uses when it counts /analyze hits.
    scope = f"{analyze_listing.__module__}.{analyze_listing.__name__}"
    reset, remaining = limiter.limiter.get_window_stats(item, limiter._key_func(request), scope)
    state = request.app.state
    start = _utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    return QuotaResponse(
        analyze_limit=item.amount,
        analyze_remaining=remaining,
        analyze_resets_at=datetime.fromtimestamp(reset, UTC) if remaining < item.amount else None,
        spend_today_usd=await state.usage.spend_since(start),
        daily_budget_usd=state.settings.DAILY_LLM_BUDGET_USD,
    )
