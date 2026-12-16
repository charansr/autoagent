"""Small expiring counters: Redis when REDIS_URL is set, else this process's memory."""

import time

from redis.asyncio import Redis


class MemoryCounters:
    # ponytail: per-process and reset on restart; set REDIS_URL to share across replicas
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._data: dict[str, tuple[float, float]] = {}

    async def get(self, key: str) -> float | None:
        value, expires = self._data.get(key, (0.0, 0.0))
        return value if expires > self._clock() else None

    async def seed(self, key: str, value: float, ttl: int) -> None:
        if await self.get(key) is None:
            self._data[key] = (value, self._clock() + ttl)

    async def incr(self, key: str, amount: float, ttl: int) -> float:
        await self.seed(key, 0.0, ttl)
        value, expires = self._data[key]
        self._data[key] = (value + amount, expires)
        return value + amount

    async def delete(self, key: str) -> None:
        self._data.pop(key, None)

    async def close(self) -> None:
        pass


class RedisCounters:
    def __init__(self, url: str):
        # Short timeouts: a sick Redis must slow requests by a second, not hang them.
        self._r = Redis.from_url(url, socket_timeout=1, socket_connect_timeout=1)

    async def get(self, key: str) -> float | None:
        value = await self._r.get(key)
        return None if value is None else float(value)

    async def seed(self, key: str, value: float, ttl: int) -> None:
        await self._r.set(key, value, ex=ttl, nx=True)

    async def incr(self, key: str, amount: float, ttl: int) -> float:
        # INCRBYFLOAT is atomic, so concurrent requests can't lose an increment. The TTL is set
        # only when the key is new (NX), in the same MULTI block.
        async with self._r.pipeline(transaction=True) as pipe:
            pipe.incrbyfloat(key, amount).expire(key, ttl, nx=True)
            value, _ = await pipe.execute()
        return float(value)

    async def delete(self, key: str) -> None:
        await self._r.delete(key)

    async def close(self) -> None:
        await self._r.aclose()


def make_counters(url: str | None):
    return RedisCounters(url) if url else MemoryCounters()
