from dataclasses import dataclass
from math import exp
from typing import Optional


@dataclass
class DealScoreResult:
    score: Optional[int]        # None means insufficient data — do not display
    low_confidence: bool        # True when local_comps < 5 (score shown with disclosure)
    local_sub: float
    national_sub: float
    dom_sub: float
    mileage_sub: float


def _rank_of(price: float, comps: list[float]) -> int:
    # Returns the 0-indexed position price would occupy in a sorted comps list.
    # bisect_left gives us the insertion point — equivalent to "how many comps
    # are cheaper than this price", which is exactly the rank we need.
    from bisect import bisect_left
    return bisect_left(sorted(comps), price)


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def deal_score(
    listing_price: float,
    local_comps: list[float],
    national_comps: list[float],
    days_on_market: int,
    listing_mileage: int,
    ymm_avg_mileage: float,
    ymm_avg_price: float,
) -> DealScoreResult:
    # -----------------------------------------------------------------------
    # Insufficient data guard.
    # The PRD requires: if national_comps < 5, return None (do not display).
    # A score computed from 2 data points is worse than no score — it gives
    # false precision. The UI shows "Deal Score: N/A" instead.
    # -----------------------------------------------------------------------
    if len(national_comps) < 5:
        return DealScoreResult(
            score=None,
            low_confidence=False,
            local_sub=0.0,
            national_sub=0.0,
            dom_sub=0.0,
            mileage_sub=0.0,
        )

    # -----------------------------------------------------------------------
    # Low confidence flag.
    # If local_comps < 5 we still compute a score but redistribute local
    # weight to national (0.50 → 0.0, national 0.20 → 0.70).
    # The score is displayed with a disclosure: "limited local data".
    # -----------------------------------------------------------------------
    low_confidence = len(local_comps) < 5

    # -----------------------------------------------------------------------
    # Step 1: Local price percentile (base weight 0.50).
    #
    # percentile = 1 - (rank / total)
    # rank = number of comps cheaper than listing_price.
    # If listing_price is lower than every comp → rank=0 → percentile=1.0 → sub=100.
    # If listing_price is higher than every comp → rank=N → percentile=0.0 → sub=0.
    #
    # In plain English: the cheaper you are vs. local listings, the higher
    # the sub-score. A score of 100 means you're cheaper than every local comp.
    # -----------------------------------------------------------------------
    if low_confidence:
        local_sub = 0.0
    else:
        local_rank = _rank_of(listing_price, local_comps)
        local_percentile = 1.0 - (local_rank / len(local_comps))
        local_sub = local_percentile * 100

    # -----------------------------------------------------------------------
    # Step 2: National price percentile (base weight 0.20, becomes 0.70 when
    # local_comps < 5).
    #
    # Same formula as local. National comps are a broader baseline —
    # they tell you if the price is reasonable nationally, not just locally.
    # -----------------------------------------------------------------------
    national_rank = _rank_of(listing_price, national_comps)
    national_percentile = 1.0 - (national_rank / len(national_comps))
    national_sub = national_percentile * 100

    # -----------------------------------------------------------------------
    # Step 3: Days-on-market factor (weight 0.15).
    #
    # Sigmoid curve: dom_factor = 100 * (1 / (1 + e^(-0.1 * (days - 14))))
    #
    # Why a sigmoid? We want a smooth curve, not a cliff:
    #   0 days  → ~20  (just listed, no signal yet)
    #   14 days → 50   (average time on market, neutral)
    #   30 days → ~83  (sitting longer → seller may be motivated)
    #   60+ days → ~99 (strong negotiation leverage)
    #
    # The insight: a listing that's been on Craigslist for 45 days is either
    # overpriced (bad) or has hidden issues (bad) — but from the buyer's
    # perspective, the seller is more likely to negotiate. We reward that.
    # -----------------------------------------------------------------------
    dom_sub = 100 * (1 / (1 + exp(-0.1 * (days_on_market - 14))))

    # -----------------------------------------------------------------------
    # Step 4: Mileage-adjusted price deviation (weight 0.15).
    #
    # A car at market price with 30k miles is a better deal than one at the
    # same price with 90k miles. This sub-score adjusts for that.
    #
    # expected_price = what you'd expect to pay given this car's mileage
    #   vs. the YMM average mileage/price.
    #
    # price_deviation = how far the actual price is from expected.
    #   Positive deviation (cheaper than expected) → good deal.
    #   Negative deviation (more expensive than expected) → bad deal.
    #
    # mileage_sub = clip(50 + price_deviation * 200, 0, 100)
    #   At expected price: 50 (neutral).
    #   25% below expected: 50 + 0.25*200 = 100 (great deal).
    #   25% above expected: 50 - 0.25*200 = 0 (overpriced for mileage).
    # -----------------------------------------------------------------------
    if ymm_avg_mileage > 0 and ymm_avg_price > 0:
        mileage_ratio = listing_mileage / ymm_avg_mileage
        expected_price = ymm_avg_price * mileage_ratio
        if expected_price == 0:
            # listing_mileage=0 (brand new car) → expected_price=0.
            # Can't compute deviation from zero — treat as maximum deal.
            mileage_sub = 100.0
        else:
            price_deviation = (expected_price - listing_price) / expected_price
            mileage_sub = _clip(50 + (price_deviation * 200), 0, 100)
    else:
        mileage_sub = 50.0  # no data → neutral

    # -----------------------------------------------------------------------
    # Step 5: Weighted sum.
    #
    # Normal weights:        low_confidence weights (local < 5):
    #   local     = 0.50       local     = 0.00  (excluded)
    #   national  = 0.20       national  = 0.70  (absorbs local's weight)
    #   dom       = 0.15       dom       = 0.15
    #   mileage   = 0.15       mileage   = 0.15
    # -----------------------------------------------------------------------
    if low_confidence:
        raw = (
            0.70 * national_sub +
            0.15 * dom_sub +
            0.15 * mileage_sub
        )
    else:
        raw = (
            0.50 * local_sub +
            0.20 * national_sub +
            0.15 * dom_sub +
            0.15 * mileage_sub
        )

    return DealScoreResult(
        score=round(raw),
        low_confidence=low_confidence,
        local_sub=local_sub,
        national_sub=national_sub,
        dom_sub=dom_sub,
        mileage_sub=mileage_sub,
    )
