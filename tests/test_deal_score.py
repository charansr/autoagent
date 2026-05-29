import pytest
from scoring.deal_score import deal_score, DealScoreResult


# Reusable comp lists used across tests.
LOCAL_COMPS    = [10000, 12000, 14000, 15000, 16000, 18000, 20000]
NATIONAL_COMPS = [9000, 11000, 13000, 14000, 15000, 16000, 17000, 19000, 21000]


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------

def test_cheap_listing_scores_high():
    # A listing priced below every comp should score near 100.
    result = deal_score(
        listing_price=8000,
        local_comps=LOCAL_COMPS,
        national_comps=NATIONAL_COMPS,
        days_on_market=30,
        listing_mileage=40000,
        ymm_avg_mileage=60000,
        ymm_avg_price=15000,
    )
    assert result.score is not None
    assert result.score >= 80, f"expected high score for cheap listing, got {result.score}"


def test_overpriced_listing_scores_low():
    # A listing priced above every comp should score near 0.
    result = deal_score(
        listing_price=30000,
        local_comps=LOCAL_COMPS,
        national_comps=NATIONAL_COMPS,
        days_on_market=3,
        listing_mileage=90000,
        ymm_avg_mileage=60000,
        ymm_avg_price=15000,
    )
    assert result.score is not None
    assert result.score <= 20, f"expected low score for overpriced listing, got {result.score}"


def test_at_market_price_scores_midrange():
    # Listing at the median of comps should score around 50.
    result = deal_score(
        listing_price=15000,
        local_comps=LOCAL_COMPS,
        national_comps=NATIONAL_COMPS,
        days_on_market=14,
        listing_mileage=60000,
        ymm_avg_mileage=60000,
        ymm_avg_price=15000,
    )
    assert result.score is not None
    assert 35 <= result.score <= 65, f"expected midrange score at market price, got {result.score}"


# ---------------------------------------------------------------------------
# Insufficient data — national comps < 5
# ---------------------------------------------------------------------------

def test_returns_none_when_national_comps_below_5():
    # PRD: if national_comps < 5, do not compute a score at all.
    # A score from 3 data points is worse than no score — false precision.
    result = deal_score(
        listing_price=15000,
        local_comps=[12000, 14000, 16000],
        national_comps=[13000, 15000],   # only 2 — below threshold
        days_on_market=10,
        listing_mileage=50000,
        ymm_avg_mileage=60000,
        ymm_avg_price=15000,
    )
    assert result.score is None, "score should be None when national_comps < 5"


def test_returns_none_when_national_comps_empty():
    # Zero national comps — most extreme insufficient data case.
    result = deal_score(
        listing_price=15000,
        local_comps=LOCAL_COMPS,
        national_comps=[],
        days_on_market=10,
        listing_mileage=50000,
        ymm_avg_mileage=60000,
        ymm_avg_price=15000,
    )
    assert result.score is None


# ---------------------------------------------------------------------------
# Low confidence — local comps < 5, weight redistributed to national
# ---------------------------------------------------------------------------

def test_low_confidence_flag_when_local_comps_below_5():
    # When local_comps < 5, score is still computed but flagged low_confidence.
    # The UI shows a disclosure: "limited local data".
    result = deal_score(
        listing_price=14000,
        local_comps=[12000, 15000],     # only 2 local comps
        national_comps=NATIONAL_COMPS,
        days_on_market=14,
        listing_mileage=60000,
        ymm_avg_mileage=60000,
        ymm_avg_price=15000,
    )
    assert result.score is not None
    assert result.low_confidence is True


def test_local_sub_is_zero_when_low_confidence():
    # When low_confidence, local_sub should be 0 and excluded from weighted sum.
    # National weight absorbs local's 0.50 share (becomes 0.70).
    result = deal_score(
        listing_price=14000,
        local_comps=[12000, 15000],
        national_comps=NATIONAL_COMPS,
        days_on_market=14,
        listing_mileage=60000,
        ymm_avg_mileage=60000,
        ymm_avg_price=15000,
    )
    assert result.local_sub == 0.0


def test_normal_case_not_flagged_low_confidence():
    result = deal_score(
        listing_price=14000,
        local_comps=LOCAL_COMPS,
        national_comps=NATIONAL_COMPS,
        days_on_market=14,
        listing_mileage=60000,
        ymm_avg_mileage=60000,
        ymm_avg_price=15000,
    )
    assert result.low_confidence is False


# ---------------------------------------------------------------------------
# Zero mileage
# ---------------------------------------------------------------------------

def test_zero_mileage_does_not_crash():
    # A brand-new listing with 0 miles should produce a valid score.
    # listing_mileage=0 means mileage_ratio=0, expected_price=0 —
    # the formula clips the result to 0-100 rather than going negative.
    result = deal_score(
        listing_price=15000,
        local_comps=LOCAL_COMPS,
        national_comps=NATIONAL_COMPS,
        days_on_market=1,
        listing_mileage=0,
        ymm_avg_mileage=60000,
        ymm_avg_price=15000,
    )
    assert result.score is not None
    assert 0 <= result.score <= 100


def test_zero_ymm_avg_mileage_uses_neutral_mileage_sub():
    # If ymm_avg_mileage=0 (no comp data for this field), mileage_sub=50.
    # We can't compute a meaningful deviation with no baseline — neutral is correct.
    result = deal_score(
        listing_price=15000,
        local_comps=LOCAL_COMPS,
        national_comps=NATIONAL_COMPS,
        days_on_market=14,
        listing_mileage=50000,
        ymm_avg_mileage=0,
        ymm_avg_price=0,
    )
    assert result.mileage_sub == 50.0


# ---------------------------------------------------------------------------
# Extreme prices
# ---------------------------------------------------------------------------

def test_score_clamped_to_100_max():
    # Even the best possible inputs should never exceed 100.
    result = deal_score(
        listing_price=1,           # essentially free
        local_comps=LOCAL_COMPS,
        national_comps=NATIONAL_COMPS,
        days_on_market=999,        # listed forever
        listing_mileage=1,         # basically new
        ymm_avg_mileage=100000,
        ymm_avg_price=20000,
    )
    assert result.score <= 100


def test_score_clamped_to_0_min():
    # Worst possible inputs should never go below 0.
    result = deal_score(
        listing_price=999999,      # absurdly overpriced
        local_comps=LOCAL_COMPS,
        national_comps=NATIONAL_COMPS,
        days_on_market=0,
        listing_mileage=500000,
        ymm_avg_mileage=60000,
        ymm_avg_price=15000,
    )
    assert result.score >= 0


# ---------------------------------------------------------------------------
# Days on market edge cases
# ---------------------------------------------------------------------------

def test_zero_days_on_market_dom_sub_near_20():
    # Sigmoid at x=0: 100 * (1/(1+e^(0.1*14))) ≈ 20.
    # Just listed — no signal yet, close to neutral-low.
    result = deal_score(
        listing_price=15000,
        local_comps=LOCAL_COMPS,
        national_comps=NATIONAL_COMPS,
        days_on_market=0,
        listing_mileage=60000,
        ymm_avg_mileage=60000,
        ymm_avg_price=15000,
    )
    assert result.dom_sub < 30


def test_long_time_on_market_dom_sub_near_100():
    # Sigmoid at x=90: approaches 99 — strong buyer leverage signal.
    result = deal_score(
        listing_price=15000,
        local_comps=LOCAL_COMPS,
        national_comps=NATIONAL_COMPS,
        days_on_market=90,
        listing_mileage=60000,
        ymm_avg_mileage=60000,
        ymm_avg_price=15000,
    )
    assert result.dom_sub > 90
