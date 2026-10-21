"""Quality bar for well-known cars, written from Charan's repeated manual findings (2026-10-21):
every common car showed "insufficient data" for Deal Score, and a clean Toyota 4Runner/Camry got a
mediocre Risk Score. These tests define "fixed". They are strict xfails until the scoring
recalibration is approved and built: when one starts passing, pytest reports XPASS(strict) and the
marker must be removed. They are not weakened, only labelled as known gaps.

Coverage test needs DATABASE_URL (read-only); the risk test is pure.
"""

import asyncpg
import pytest

from app.config import get_settings
from app.repositories.market_comps_repository import MarketCompsRepository
from app.routes.analyze import YMM_AVG_COMPLAINTS, YMM_AVG_COMPLAINTS_DEFAULT
from scoring.risk_score import risk_score

# What a shopper actually opens on Craigslist: popular models across a normal range of years.
COMMON_CARS = [
    (2005, "Toyota", "4Runner"), (2019, "Toyota", "Camry"), (2020, "Toyota", "Camry"),
    (2012, "Toyota", "RAV4"), (2019, "Honda", "Civic"), (2018, "Toyota", "Camry"),
    (2010, "Honda", "Accord"), (2008, "Honda", "Civic"), (2011, "Ford", "F-150"),
    (2017, "Nissan", "Altima"), (2014, "Chevrolet", "Silverado 1500"), (2021, "Toyota", "Corolla"),
]  # fmt: skip


@pytest.mark.integration
@pytest.mark.xfail(strict=True, reason="exact-year comps only; needs approved comps recalibration")
async def test_common_cars_have_enough_comps_for_a_deal_score():
    pool = await asyncpg.create_pool(get_settings().DATABASE_URL, min_size=1, max_size=2)
    try:
        repo = MarketCompsRepository(pool)
        short = [
            f"{y} {mk} {md}: {n} comps"
            for y, mk, md in COMMON_CARS
            if (n := len(await repo.get_comps(mk, md, y))) < 5
        ]
    finally:
        await pool.close()
    assert not short, "Deal Score would be 'insufficient data' for: " + "; ".join(short)


# Typical NHTSA complaint counts seen on real listings analysed so far (popular models always
# have hundreds of complaints because so many were sold).
RELIABLE_CLEAN_CARS = [
    ("2005 Toyota 4Runner", "Toyota", "4Runner", 425),
    ("2012 Toyota RAV4", "Toyota", "RAV4", 266),
    ("2016 Toyota Camry", "Toyota", "Camry", 189),
    ("2019 Toyota Camry", "Toyota", "Camry", 275),
]


@pytest.mark.xfail(strict=True, reason="complaint sub-score is 0 for every popular model")
@pytest.mark.parametrize(("name", "make", "model", "complaints"), RELIABLE_CLEAN_CARS)
def test_clean_one_owner_reliable_car_is_not_rated_risky(name, make, model, complaints):
    avg = YMM_AVG_COMPLAINTS.get((make, model), YMM_AVG_COMPLAINTS_DEFAULT)
    r = risk_score(
        open_recall_count=0, closed_recall_count=0,
        complaint_count=complaints, ymm_avg_complaint_count=avg,
        owner_count=1, owner_count_confidence=0.9,
        accident_mentioned=False, accident_confidence=0.9,
        rag_reliability_score=None,
    )  # fmt: skip
    assert r.score >= 75, f"{name}: clean listing scored {r.score} (green band starts at 75)"
