"""Fuel inputs for the monthly-cost formula: a car's EPA MPG (fueleconomy.gov, no key) and the
local gas price (EIA, free key). Both are estimates with a fallback, so neither can fail a request."""

import logging
import time

import httpx

from scoring.cost import GAS_PRICE_PER_GALLON as DEFAULT_GAS_PRICE

logger = logging.getLogger(__name__)

MPG_BASE = "https://www.fueleconomy.gov/ws/rest/vehicle"
EIA_URL = "https://api.eia.gov/v2/petroleum/pri/gnd/data/"
GAS_TTL = 7 * 86_400  # PRD: 7-day cache; the series is weekly
MPG_TTL = 30 * 86_400

# Used when fueleconomy.gov is unreachable.
EPA_MPG: dict[tuple[str, str], float] = {
    ("Honda", "Civic"): 32.0,
    ("Toyota", "Camry"): 32.0,
    ("Ford", "F-150"): 20.0,
    ("Chevrolet", "Silverado 1500"): 18.0,
    ("Honda", "Accord"): 30.0,
    ("Toyota", "Corolla"): 34.0,
    ("Nissan", "Altima"): 28.0,
    ("Chevrolet", "Corvette"): 19.0,
}
EPA_MPG_DEFAULT = 25.0
MPG_RETRY_AFTER = 600  # seconds to leave fueleconomy.gov alone after a failed lookup


def fallback_mpg(make: str, model: str) -> float:
    lookup = {(m.lower(), n.lower()): v for (m, n), v in EPA_MPG.items()}
    return lookup.get((make.lower(), model.lower()), EPA_MPG_DEFAULT)


# EIA publishes weekly regular-gas prices for these states only; everyone else gets the estimate.
STATE_ZIPS: dict[str, tuple[tuple[int, int], ...]] = {
    "CA": ((900, 961),),
    "CO": ((800, 816),),
    "FL": ((320, 349),),
    "MA": ((10, 27),),
    "MN": ((550, 567),),
    "NY": ((100, 149),),
    "OH": ((430, 459),),
    "TX": ((750, 799),),
    "WA": ((980, 994),),
}
DUOAREA = {  # EIA's area codes
    "CA": "SCA", "CO": "SCO", "FL": "SFL", "MA": "SMA", "MN": "SMN",
    "NY": "SNY", "OH": "SOH", "TX": "STX", "WA": "SWA",
}  # fmt: skip


def state_for_zip(zip_code: str | None) -> str | None:
    if not zip_code or not zip_code[:3].isdigit():
        return None
    prefix = int(zip_code[:3])
    return next(
        (s for s, ranges in STATE_ZIPS.items() if any(lo <= prefix <= hi for lo, hi in ranges)),
        None,
    )


def _items(payload: dict) -> list[dict]:
    """fueleconomy.gov returns a bare object instead of a list when there is one item."""
    items = (payload or {}).get("menuItem") or []
    return items if isinstance(items, list) else [items]


class FuelClient:
    def __init__(self, eia_api_key: str | None, client: httpx.AsyncClient | None = None):
        self._key = eia_api_key
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(5.0))
        # ponytail: per-process cache; move to Redis if several API replicas hammer these sites
        self._cache: dict[tuple, tuple[float, float]] = {}
        self._failed: dict[tuple, float] = {}  # negative cache: an outage costs one timeout

    async def close(self) -> None:
        await self._client.aclose()

    def _cached(self, key: tuple, ttl: float) -> float | None:
        hit = self._cache.get(key)
        return hit[1] if hit and time.monotonic() - hit[0] < ttl else None

    async def _get(self, url: str, **params) -> dict:
        r = await self._client.get(url, params=params, headers={"Accept": "application/json"})
        r.raise_for_status()
        return r.json()

    async def mpg(self, make: str, model: str, year: int) -> float:
        key = ("mpg", make.lower(), model.lower(), year)
        if (hit := self._cached(key, MPG_TTL)) is not None:
            return hit
        failed_at = self._failed.get(key)
        if failed_at is not None and time.monotonic() - failed_at < MPG_RETRY_AFTER:
            return fallback_mpg(make, model)
        try:
            models = _items(await self._get(f"{MPG_BASE}/menu/model", year=year, make=make))
            # Their names carry body and drive suffixes ("Civic 4Dr"), so match on the start.
            name = next(m["value"] for m in models if m["value"].lower().startswith(model.lower()))
            options = _items(
                await self._get(f"{MPG_BASE}/menu/options", year=year, make=make, model=name)
            )
            value = float((await self._get(f"{MPG_BASE}/{int(options[0]['value'])}"))["comb08"])
        except Exception as e:
            logger.info("MPG lookup failed for %s %s %s: %s", year, make, model, type(e).__name__)
            self._failed[key] = time.monotonic()
            return fallback_mpg(make, model)
        self._cache[key] = (time.monotonic(), value)
        return value

    async def gas_price(self, zip_code: str | None) -> float:
        state = state_for_zip(zip_code)
        if not state or not self._key:
            return DEFAULT_GAS_PRICE
        if (hit := self._cached(("gas", state), GAS_TTL)) is not None:
            return hit
        try:
            data = await self._get(
                EIA_URL,
                **{
                    "api_key": self._key,
                    "frequency": "weekly",
                    "data[0]": "value",
                    "facets[product][]": "EPMR",  # regular gasoline
                    "facets[duoarea][]": DUOAREA[state],
                    "sort[0][column]": "period",
                    "sort[0][direction]": "desc",
                    "length": 1,
                },
            )
            value = float(data["response"]["data"][0]["value"])
        except Exception as e:
            # Never log the exception text: the request URL carries the API key.
            logger.warning("EIA gas price lookup failed: %s", type(e).__name__)
            return DEFAULT_GAS_PRICE
        self._cache[("gas", state)] = (time.monotonic(), value)
        return value
