import logging
import time
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from app.clients.fuel import FuelClient
from app.clients.nhtsa import NHTSAClient
from app.repositories.alerts_repository import AlertsRepository
from app.repositories.copilot_repository import CopilotRepository
from app.repositories.embedding_repository import EmbeddingRepository
from app.repositories.feedback_repository import FeedbackRepository
from app.repositories.listing_repository import ListingRepository
from app.repositories.market_comps_repository import MarketCompsRepository
from app.repositories.preferences_repository import PreferencesRepository
from app.repositories.reliability_repository import ReliabilityRepository
from app.repositories.saved_listings_repository import SavedListingsRepository
from app.repositories.scores_repository import ScoresRepository
from app.repositories.usage_repository import UsageRepository
from app.repositories.user_repository import UserRepository
from app.services.analysis import Analyzer
from app.services.llm import LLMService
from app.services.quotas import consume

logger = logging.getLogger(__name__)


def get_nhtsa_client(request: Request) -> NHTSAClient:
    return request.app.state.nhtsa


def get_llm_service(request: Request) -> LLMService:
    return request.app.state.llm


def get_listing_repo(request: Request) -> ListingRepository:
    return ListingRepository(request.app.state.pool)


def get_user_repo(request: Request) -> UserRepository:
    return UserRepository(request.app.state.pool)


def get_market_comps_repo(request: Request) -> MarketCompsRepository:
    return MarketCompsRepository(request.app.state.pool)


def get_scores_repo(request: Request) -> ScoresRepository:
    return ScoresRepository(request.app.state.pool)


def get_reliability_repo(request: Request) -> ReliabilityRepository:
    return ReliabilityRepository(request.app.state.pool)


def get_embedding_repo(request: Request) -> EmbeddingRepository:
    return EmbeddingRepository(
        request.app.state.pool, request.app.state.settings.SIMILARITY_THRESHOLD
    )


def get_copilot_repo(request: Request) -> CopilotRepository:
    return CopilotRepository(request.app.state.pool)


def get_feedback_repo(request: Request) -> FeedbackRepository:
    return FeedbackRepository(request.app.state.pool)


def get_preferences_repo(request: Request) -> PreferencesRepository:
    return PreferencesRepository(request.app.state.pool)


def get_alerts_repo(request: Request) -> AlertsRepository:
    return AlertsRepository(request.app.state.pool)


def get_saved_repo(request: Request) -> SavedListingsRepository:
    return SavedListingsRepository(request.app.state.pool)


JWKS_REFETCH_S = 60  # at most one refetch a minute, so junk tokens can't hammer Supabase


def fetch_jwks(url: str) -> dict:
    """Fetch Supabase's signing keys; raises on HTTP errors or a body without a 'keys' list."""
    response = httpx.get(url, timeout=10)
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict) or not isinstance(body.get("keys"), list):
        raise RuntimeError("JWKS response has no 'keys' list")
    return body


def _refresh_jwks_if_kid_unknown(request: Request, token: str) -> None:
    # A rotated Supabase key would otherwise 401 everyone until the next deploy.
    state = request.app.state
    try:
        kid = jwt.get_unverified_header(token).get("kid")
    except JWTError:
        return  # decode below rejects it
    if kid in {k.get("kid") for k in state.jwks["keys"]}:
        return
    now = time.monotonic()
    if now - getattr(state, "jwks_fetched_at", float("-inf")) < JWKS_REFETCH_S:
        return
    state.jwks_fetched_at = now  # set first: a failing fetch is rate-limited too
    try:
        state.jwks = fetch_jwks(state.settings.jwks_url)
    except Exception as e:
        logger.warning("JWKS refetch failed (%s); keeping cached keys", type(e).__name__)


def get_token_claims(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(HTTPBearer()),
) -> dict:
    _refresh_jwks_if_kid_unknown(request, credentials.credentials)
    try:
        return jwt.decode(
            credentials.credentials,
            request.app.state.jwks,
            algorithms=["ES256"],
            audience="authenticated",
        )
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token"
        ) from None


def get_fuel_client(request: Request) -> FuelClient:
    return request.app.state.fuel


def get_analyzer(
    listings: ListingRepository = Depends(get_listing_repo),
    comps: MarketCompsRepository = Depends(get_market_comps_repo),
    scores: ScoresRepository = Depends(get_scores_repo),
    nhtsa: NHTSAClient = Depends(get_nhtsa_client),
    llm: LLMService = Depends(get_llm_service),
    embeddings: EmbeddingRepository = Depends(get_embedding_repo),
    reliability: ReliabilityRepository = Depends(get_reliability_repo),
    fuel: FuelClient = Depends(get_fuel_client),
) -> Analyzer:
    return Analyzer(listings, comps, scores, nhtsa, llm, embeddings, reliability, fuel)


def get_current_user_id(claims: dict = Depends(get_token_claims)) -> str:
    return claims["sub"]


def get_usage_repo(request: Request) -> UsageRepository:
    return request.app.state.usage


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def require_llm_budget(request: Request) -> None:
    """Circuit breaker (called by routes right before they would spend, not as a blanket
    dependency, so free cache hits still work): 503 once today's (UTC) LLM spend reaches the daily budget.
    Postgres SUM over llm_usage, no Redis (rule 11); Phase 6 swaps in a Redis counter."""
    now = _utcnow()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    budget = request.app.state.settings.DAILY_LLM_BUDGET_USD
    spent = await request.app.state.usage.spend_since(start)
    if spent >= budget:
        reset_at = (start + timedelta(days=1)).isoformat()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"error": "daily LLM budget reached", "reset_at": reset_at},
        )
    if spent >= 0.8 * budget:
        logger.warning("LLM spend $%.2f is over 80%% of the $%.2f daily budget", spent, budget)


async def use_quota(request: Request, kind: str, user_id: str) -> None:
    limit = getattr(request.app.state.settings, f"QUOTA_{kind.upper()}_PER_DAY")
    await consume(request.app.state.counters, kind, user_id, limit, _utcnow())


def require_quota(kind: str):
    async def dependency(request: Request, user_id: str = Depends(get_current_user_id)) -> None:
        await use_quota(request, kind, user_id)

    return dependency


async def require_chat_quota(
    request: Request,
    user_id: str = Depends(get_current_user_id),
    repo: CopilotRepository = Depends(get_copilot_repo),
) -> None:
    """Per-user /chat limit (hourly and daily), 429 with reset_at. The global budget breaker
    protects total spend; this stops one user from using all of it."""
    s = request.app.state.settings
    for window, limit in (
        (timedelta(hours=1), s.CHAT_LIMIT_PER_HOUR),
        (timedelta(days=1), s.CHAT_LIMIT_PER_DAY),
    ):
        count, oldest = await repo.user_message_window(user_id, window)
        if count >= limit:
            reset_at = (oldest + window).isoformat()
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={"error": "chat limit reached", "reset_at": reset_at},
            )
