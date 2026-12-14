"""Per-user daily quotas (PRD §12.2). They stop one account from using the whole shared budget."""

import logging
from datetime import datetime, timedelta

from fastapi import HTTPException, status

logger = logging.getLogger(__name__)
TTL = 48 * 3600

NOUNS = {"analyses": "analyses", "comparisons": "comparisons", "drafts": "seller drafts"}


def _key(kind: str, user_id: str, now: datetime) -> str:
    return f"quota:{kind}:{user_id}:{now:%Y-%m-%d}"


async def consume(counters, kind: str, user_id: str, limit: int, now: datetime) -> None:
    """Count one use; 429 with the reset time once today's (UTC) limit is passed."""
    try:
        used = await counters.incr(_key(kind, user_id, now), 1, TTL)
    except Exception:
        # Fail open: this is fairness, not safety. The budget breaker still caps spend.
        logger.warning("quota counter unavailable; allowing %s for %s", kind, user_id)
        return
    if used > limit:
        reset_at = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "error": f"You've used all {limit} {NOUNS[kind]} for today. "
                "The limit resets at midnight UTC.",
                "reset_at": reset_at.isoformat(),
            },
        )


async def used_today(counters, kind: str, user_id: str, now: datetime) -> int:
    try:
        return int(await counters.get(_key(kind, user_id, now)) or 0)
    except Exception:
        return 0
