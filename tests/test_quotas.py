"""Spend counter (Redis in production, Postgres as the source of truth) and per-user daily quotas."""

from datetime import UTC, datetime

import pytest
from fastapi import HTTPException

from app.services.budget import Budget
from app.services.counters import MemoryCounters
from app.services.quotas import consume

NOON = datetime(2026, 3, 1, 12, tzinfo=UTC)
DAY = NOON.replace(hour=0)
ROW = dict(user_id=None, endpoint="e", model="m", prompt_tokens=1, completion_tokens=1)


class Usage:
    def __init__(self, spent=0.0):
        self.spent, self.sums = spent, 0

    async def log(self, **row):
        self.spent += row["cost_usd"]

    async def spend_since(self, start):
        self.sums += 1
        return self.spent


class Down:
    async def get(self, key):
        raise ConnectionError("redis is down")

    async def incr(self, *a):
        raise ConnectionError("redis is down")

    async def seed(self, *a):
        raise ConnectionError("redis is down")


async def test_spend_is_read_from_the_counter_after_one_database_sum():
    usage = Usage(spent=1.0)
    budget = Budget(usage, MemoryCounters(), clock=lambda: NOON)
    assert await budget.spend_since(DAY) == 1.0
    await budget.log(cost_usd=0.5, **ROW)
    assert await budget.spend_since(DAY) == 1.5
    assert usage.sums == 1  # the counter replaced the SUM


async def test_a_counter_lost_mid_day_is_rebuilt_from_the_database():
    usage = Usage(spent=4.0)
    assert await Budget(usage, MemoryCounters(), clock=lambda: NOON).spend_since(DAY) == 4.0


async def test_counter_outage_falls_back_to_the_database_and_still_logs():
    usage = Usage(spent=2.0)
    budget = Budget(usage, Down(), clock=lambda: NOON)
    await budget.log(cost_usd=1.0, **ROW)
    assert await budget.spend_since(DAY) == 3.0


async def test_quota_allows_up_to_the_limit_then_429_with_reset_time():
    counters = MemoryCounters()
    for _ in range(2):
        await consume(counters, "analyses", "u1", 2, NOON)
    with pytest.raises(HTTPException) as e:
        await consume(counters, "analyses", "u1", 2, NOON)
    assert e.value.status_code == 429
    assert e.value.detail["reset_at"] == "2026-03-02T00:00:00+00:00"
    assert "2 analyses" in e.value.detail["error"]
    await consume(counters, "analyses", "u2", 2, NOON)  # per user
    await consume(counters, "analyses", "u1", 2, NOON.replace(day=2))  # per day


async def test_quota_does_not_block_users_when_the_counter_is_down():
    await consume(Down(), "analyses", "u1", 0, NOON)  # the budget breaker still protects spend


async def test_memory_counters_expire():
    now = [0.0]
    c = MemoryCounters(clock=lambda: now[0])
    await c.incr("k", 1, ttl=10)
    now[0] = 11
    assert await c.get("k") is None


async def test_a_counter_that_expired_between_get_and_incr_is_reseeded_not_left_too_low():
    usage = Usage(spent=4.0)

    class Racy(MemoryCounters):
        async def get(self, key):
            value = await super().get(key)
            if value is not None and not getattr(self, "raced", False):
                self.raced = True
                self._data.pop(key)  # key expires right after the existence check
            return value

    counters = Racy()
    budget = Budget(usage, counters, clock=lambda: NOON)
    assert await budget.spend_since(DAY) == 4.0
    await budget.log(cost_usd=1.0, **ROW)  # usage.spent is now 5.0
    assert await budget.spend_since(DAY) == 5.0  # not 1.0
