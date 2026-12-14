from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request
from limits import parse
from pydantic import BaseModel

from app.dependencies import _utcnow, get_copilot_repo, get_current_user_id
from app.limiter import ANALYZE_LIMIT, limiter
from app.repositories.copilot_repository import CopilotRepository
from app.routes.analyze import analyze_listing
from app.services.quotas import used_today

router = APIRouter()


class DailyQuota(BaseModel):
    name: str
    used: int
    limit: int


class QuotaResponse(BaseModel):
    analyze_limit: int  # per-IP /analyze calls allowed per window
    analyze_remaining: int
    analyze_resets_at: datetime | None  # None while the IP's window is untouched
    spend_today_usd: float
    daily_budget_usd: float
    daily: list[DailyQuota]  # this user's limits, reset at midnight UTC


@router.get("/api/v1/quota", response_model=QuotaResponse)
async def get_quota(
    request: Request,
    user_id: str = Depends(get_current_user_id),
    copilot: CopilotRepository = Depends(get_copilot_repo),
):
    item = parse(ANALYZE_LIMIT)
    # Same (key, scope) slowapi uses when it counts /analyze hits.
    scope = f"{analyze_listing.__module__}.{analyze_listing.__name__}"
    reset, remaining = limiter.limiter.get_window_stats(item, limiter._key_func(request), scope)
    state = request.app.state
    now = _utcnow()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    daily = [
        DailyQuota(
            name=label,
            limit=(limit := getattr(state.settings, f"QUOTA_{kind.upper()}_PER_DAY")),
            # a refused attempt still increments the counter, so cap what is shown
            used=min(limit, await used_today(state.counters, kind, user_id, now)),
        )
        for kind, label in (
            ("analyses", "Analyses"),
            ("comparisons", "Comparisons"),
            ("drafts", "Seller drafts"),
        )
    ]
    messages, _ = await copilot.user_message_window(user_id, timedelta(days=1))
    daily.append(
        DailyQuota(
            name="Copilot messages (last 24 hours)",
            used=messages,
            limit=state.settings.CHAT_LIMIT_PER_DAY,
        )
    )
    return QuotaResponse(
        daily=daily,
        analyze_limit=item.amount,
        analyze_remaining=remaining,
        analyze_resets_at=datetime.fromtimestamp(reset, UTC) if remaining < item.amount else None,
        spend_today_usd=await state.usage.spend_since(start),
        daily_budget_usd=state.settings.DAILY_LLM_BUDGET_USD,
    )
