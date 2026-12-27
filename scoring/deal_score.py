from bisect import bisect_left
from dataclasses import dataclass
from math import exp

MIN_COMPS = 5


@dataclass
class DealScoreResult:
    score: int | None  # None = insufficient data
    low_confidence: bool
    local_sub: float
    national_sub: float
    dom_sub: float
    mileage_sub: float


def _cheaper_than_pct(price: float, comps: list[float]) -> float:
    """100 when the price undercuts every comp, 0 when every comp is cheaper."""
    rank = bisect_left(sorted(comps), price)  # how many comps are cheaper
    return (1.0 - rank / len(comps)) * 100


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def deal_score(
    listing_price: float,
    local_comps: list[float],
    national_comps: list[float],
    days_on_market: int,
    listing_mileage: int,
    ymm_avg_mileage: float,
) -> DealScoreResult:
    """How good the asking price is, 0-100 (higher is better).

        0.50 local price percentile + 0.20 national price percentile
      + 0.15 days on market         + 0.15 mileage against the average for this car

    With fewer than 5 local comps the local weight moves to the national term and the result is
    flagged low confidence. With fewer than 5 national comps there is no score at all: a number
    computed from two data points is worse than none.
    """
    if len(national_comps) < MIN_COMPS:
        return DealScoreResult(
            score=None,
            low_confidence=False,
            local_sub=0.0,
            national_sub=0.0,
            dom_sub=0.0,
            mileage_sub=0.0,
        )

    low_confidence = len(local_comps) < MIN_COMPS
    local_sub = 0.0 if low_confidence else _cheaper_than_pct(listing_price, local_comps)
    national_sub = _cheaper_than_pct(listing_price, national_comps)

    # Sigmoid centred on 14 days (about 20 when just listed, 50 at 14 days, 83 at 30). The longer
    # a car sits, the more room there is to negotiate.
    dom_sub = 100 * (1 / (1 + exp(-0.1 * (days_on_market - 14))))

    # Mileage only. Price is already covered by the percentile terms, and scaling an expected
    # price by mileage would reward high-mileage cars. 50 = average, 100 = zero miles.
    if ymm_avg_mileage > 0:
        mileage_delta_ratio = (ymm_avg_mileage - listing_mileage) / ymm_avg_mileage
        mileage_sub = _clip(50 + mileage_delta_ratio * 50, 0, 100)
    else:
        mileage_sub = 50.0

    if low_confidence:
        raw = 0.70 * national_sub + 0.15 * dom_sub + 0.15 * mileage_sub
    else:
        raw = 0.50 * local_sub + 0.20 * national_sub + 0.15 * dom_sub + 0.15 * mileage_sub

    return DealScoreResult(
        score=round(raw),
        low_confidence=low_confidence,
        local_sub=local_sub,
        national_sub=national_sub,
        dom_sub=dom_sub,
        mileage_sub=mileage_sub,
    )
