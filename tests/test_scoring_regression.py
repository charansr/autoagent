"""
Golden regression suite: 50 scoring scenarios, plus direction checks.

Each case defines all scoring inputs inline (no API calls, no DB queries)
and asserts that outputs fall within expected ranges. If a formula change
causes a case to fall outside its range, the test fails and blocks the merge.

Run with: pytest tests/test_scoring_regression.py -v
"""

import pytest

from scoring.cost import monthly_cost
from scoring.deal_score import deal_score
from scoring.risk_score import risk_score

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def score_all(case: dict) -> dict:
    """Run all three scoring functions against a case dict and return results."""
    deal = deal_score(**case["deal_inputs"])
    risk = risk_score(**case["risk_inputs"])
    cost = monthly_cost(**case["cost_inputs"])
    return {"deal": deal, "risk": risk, "cost": cost}


def assert_in_range(value, low, high, label):
    assert value is not None, f"{label}: expected a score but got None"
    assert low <= value <= high, f"{label}: {value} outside expected range [{low}, {high}]"


# ---------------------------------------------------------------------------
# Shared comp sets reused across cases
# ---------------------------------------------------------------------------

CIVIC_COMPS = [11000, 12500, 13000, 14000, 15000, 15500, 16000, 17000, 18000]
CAMRY_COMPS = [14000, 15500, 16500, 17500, 18000, 19000, 20000, 21000, 22000]
F150_COMPS = [22000, 24000, 26000, 28000, 29000, 30000, 32000, 34000, 35000]
SILVERADO_COMPS = [18000, 19000, 20000, 21000, 22000, 23000, 24000, 25000, 26000]
SMALL_COMPS = [13000, 15000, 17000]  # < 5 → low_confidence


# ---------------------------------------------------------------------------
# Case 1: Clean cheap Honda Civic — great deal, low risk
# Price well below market, 1 owner, no accident, below-avg complaints.
# ---------------------------------------------------------------------------
CASE_1 = {
    "label": "cheap clean Civic",
    "deal_inputs": dict(
        listing_price=11500,
        local_comps=CIVIC_COMPS,
        national_comps=CIVIC_COMPS,
        days_on_market=10,
        listing_mileage=40000,
        ymm_avg_mileage=70000,
        ymm_avg_price=15000,
    ),
    "risk_inputs": dict(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=10,
        ymm_avg_complaint_count=45,
        owner_count=1,
        owner_count_confidence=0.95,
        accident_mentioned=False,
        accident_confidence=0.95,
    ),
    "cost_inputs": dict(
        listing_price=11500,
        epa_combined_mpg=32.0,
        vehicle_year=2019,
        vehicle_class="Sedan/Saloon",
        make="Honda",
        model="Civic",
    ),
    "expected_deal": (69, 89),
    "expected_risk": (87, 100),
    "expected_cost": (460, 670),
}


# ---------------------------------------------------------------------------
# Case 2: Toyota Camry at market price, two closed recalls — fair deal, good risk
# Closed recalls should give a small bonus, not a penalty.
# ---------------------------------------------------------------------------
CASE_2 = {
    "label": "at-market Camry with closed recalls",
    "deal_inputs": dict(
        listing_price=18500,
        local_comps=CAMRY_COMPS,
        national_comps=CAMRY_COMPS,
        days_on_market=14,
        listing_mileage=55000,
        ymm_avg_mileage=60000,
        ymm_avg_price=18000,
    ),
    "risk_inputs": dict(
        open_recall_count=0,
        closed_recall_count=2,
        complaint_count=30,
        ymm_avg_complaint_count=60,
        owner_count=2,
        owner_count_confidence=0.9,
        accident_mentioned=False,
        accident_confidence=0.9,
    ),
    "cost_inputs": dict(
        listing_price=18500,
        epa_combined_mpg=32.0,
        vehicle_year=2019,
        vehicle_class="Sedan/Saloon",
        make="Toyota",
        model="Camry",
    ),
    "expected_deal": (37, 57),
    "expected_risk": (78, 98),
    "expected_cost": (630, 840),
}


# ---------------------------------------------------------------------------
# Case 3: Ford F-150 overpriced, high complaint volume — bad deal, elevated risk
# Price above market + 3x avg complaints should pull both scores down.
# ---------------------------------------------------------------------------
CASE_3 = {
    "label": "overpriced F-150 with high complaints",
    "deal_inputs": dict(
        listing_price=36000,
        local_comps=F150_COMPS,
        national_comps=F150_COMPS,
        days_on_market=3,
        listing_mileage=72000,
        ymm_avg_mileage=50000,
        ymm_avg_price=28000,
    ),
    "risk_inputs": dict(
        open_recall_count=0,
        closed_recall_count=1,
        complaint_count=360,
        ymm_avg_complaint_count=120,
        owner_count=2,
        owner_count_confidence=0.85,
        accident_mentioned=False,
        accident_confidence=0.9,
    ),
    "cost_inputs": dict(
        listing_price=36000,
        epa_combined_mpg=20.0,
        vehicle_year=2020,
        vehicle_class="Pickup",
        make="Ford",
        model="F-150",
    ),
    "expected_deal": (0, 18),
    "expected_risk": (58, 78),
    "expected_cost": (1170, 1380),
}


# ---------------------------------------------------------------------------
# Case 4: Honda Accord with open Takata recall — fair price but high risk
# One open recall = -15pts on recall sub. Risk score should be clearly impacted.
# ---------------------------------------------------------------------------
CASE_4 = {
    "label": "Accord with open recall",
    "deal_inputs": dict(
        listing_price=14000,
        local_comps=CIVIC_COMPS,
        national_comps=CIVIC_COMPS,
        days_on_market=20,
        listing_mileage=68000,
        ymm_avg_mileage=65000,
        ymm_avg_price=15000,
    ),
    "risk_inputs": dict(
        open_recall_count=1,
        closed_recall_count=0,
        complaint_count=40,
        ymm_avg_complaint_count=55,
        owner_count=1,
        owner_count_confidence=0.9,
        accident_mentioned=False,
        accident_confidence=0.9,
    ),
    "cost_inputs": dict(
        listing_price=14000,
        epa_combined_mpg=30.0,
        vehicle_year=2017,
        vehicle_class="Sedan/Saloon",
        make="Honda",
        model="Accord",
    ),
    "expected_deal": (54, 74),
    "expected_risk": (76, 96),
    "expected_cost": (535, 745),
}


# ---------------------------------------------------------------------------
# Case 5: Silverado with accident mentioned — bad deal, high risk
# accident_mentioned=True applies -80pt penalty to accident_sub (score = 20).
# ---------------------------------------------------------------------------
CASE_5 = {
    "label": "Silverado with accident",
    "deal_inputs": dict(
        listing_price=24000,
        local_comps=SILVERADO_COMPS,
        national_comps=SILVERADO_COMPS,
        days_on_market=5,
        listing_mileage=118000,
        ymm_avg_mileage=70000,
        ymm_avg_price=22000,
    ),
    "risk_inputs": dict(
        open_recall_count=0,
        closed_recall_count=1,
        complaint_count=100,
        ymm_avg_complaint_count=90,
        owner_count=3,
        owner_count_confidence=0.85,
        accident_mentioned=True,
        accident_confidence=0.92,
    ),
    "cost_inputs": dict(
        listing_price=24000,
        epa_combined_mpg=18.0,
        vehicle_year=2015,
        vehicle_class="Pickup",
        make="Chevrolet",
        model="Silverado 1500",
    ),
    "expected_deal": (20, 40),
    "expected_risk": (44, 64),
    "expected_cost": (840, 1050),
}


# ---------------------------------------------------------------------------
# Case 6: Brand new low-mileage car, priced at market — deal score driven
# by mileage adjustment (low miles vs. avg = better deal).
# ---------------------------------------------------------------------------
CASE_6 = {
    "label": "low mileage at market price",
    "deal_inputs": dict(
        listing_price=15000,
        local_comps=CIVIC_COMPS,
        national_comps=CIVIC_COMPS,
        days_on_market=7,
        listing_mileage=18000,
        ymm_avg_mileage=65000,
        ymm_avg_price=15000,
    ),
    "risk_inputs": dict(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=8,
        ymm_avg_complaint_count=45,
        owner_count=1,
        owner_count_confidence=0.95,
        accident_mentioned=False,
        accident_confidence=0.95,
    ),
    "cost_inputs": dict(
        listing_price=15000,
        epa_combined_mpg=32.0,
        vehicle_year=2021,
        vehicle_class="Sedan/Saloon",
        make="Honda",
        model="Civic",
    ),
    "expected_deal": (47, 67),
    "expected_risk": (88, 100),
    "expected_cost": (580, 790),
}


# ---------------------------------------------------------------------------
# Case 7: High mileage car at discounted price — mid scores
# Discount offsets the mileage penalty but doesn't fully compensate.
# ---------------------------------------------------------------------------
CASE_7 = {
    "label": "high mileage discounted Camry",
    "deal_inputs": dict(
        listing_price=12000,
        local_comps=CAMRY_COMPS,
        national_comps=CAMRY_COMPS,
        days_on_market=25,
        listing_mileage=130000,
        ymm_avg_mileage=60000,
        ymm_avg_price=18000,
    ),
    "risk_inputs": dict(
        open_recall_count=0,
        closed_recall_count=1,
        complaint_count=35,
        ymm_avg_complaint_count=60,
        owner_count=2,
        owner_count_confidence=0.8,
        accident_mentioned=False,
        accident_confidence=0.85,
    ),
    "cost_inputs": dict(
        listing_price=12000,
        epa_combined_mpg=32.0,
        vehicle_year=2016,
        vehicle_class="Sedan/Saloon",
        make="Toyota",
        model="Camry",
    ),
    "expected_deal": (71, 91),
    "expected_risk": (77, 97),
    "expected_cost": (470, 680),
}


# ---------------------------------------------------------------------------
# Case 8: No comps available — deal score must be None
# Tests the insufficient data path the UI handles with "N/A".
# ---------------------------------------------------------------------------
CASE_8 = {
    "label": "no comps — deal score None",
    "deal_inputs": dict(
        listing_price=23900,
        local_comps=[],
        national_comps=[],
        days_on_market=10,
        listing_mileage=50000,
        ymm_avg_mileage=55000,
        ymm_avg_price=22000,
    ),
    "risk_inputs": dict(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=15,
        ymm_avg_complaint_count=25,
        owner_count=1,
        owner_count_confidence=0.9,
        accident_mentioned=False,
        accident_confidence=0.95,
    ),
    "cost_inputs": dict(
        listing_price=23900,
        epa_combined_mpg=19.0,
        vehicle_year=2007,
        vehicle_class="Convertible/Cabriolet",
        make="Chevrolet",
        model="Corvette",
    ),
    "expected_deal": None,  # None = insufficient data, not a score range
    "expected_risk": (82, 100),
    "expected_cost": (840, 1055),
}


# ---------------------------------------------------------------------------
# Case 9: Fewer than 5 local comps — low_confidence flag set
# Score is computed but flagged. Weights redistribute to national.
# ---------------------------------------------------------------------------
CASE_9 = {
    "label": "low confidence — few local comps",
    "deal_inputs": dict(
        listing_price=14000,
        local_comps=SMALL_COMPS,
        national_comps=CIVIC_COMPS,
        days_on_market=14,
        listing_mileage=60000,
        ymm_avg_mileage=65000,
        ymm_avg_price=15000,
    ),
    "risk_inputs": dict(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=20,
        ymm_avg_complaint_count=45,
        owner_count=None,
        owner_count_confidence=0.0,
        accident_mentioned=None,
        accident_confidence=0.0,
    ),
    "cost_inputs": dict(
        listing_price=14000,
        epa_combined_mpg=32.0,
        vehicle_year=2018,
        vehicle_class="Sedan/Saloon",
        make="Honda",
        model="Civic",
    ),
    "expected_deal": (52, 72),
    "expected_risk": (79, 99),
    "expected_cost": (520, 730),
}


# ---------------------------------------------------------------------------
# Case 10: Multiple open recalls — risk score heavily penalised
# 3 open recalls = -45pts on recall_sub alone (100 - 45 = 55).
# ---------------------------------------------------------------------------
CASE_10 = {
    "label": "three open recalls",
    "deal_inputs": dict(
        listing_price=15000,
        local_comps=CAMRY_COMPS,
        national_comps=CAMRY_COMPS,
        days_on_market=30,
        listing_mileage=55000,
        ymm_avg_mileage=60000,
        ymm_avg_price=18000,
    ),
    "risk_inputs": dict(
        open_recall_count=3,
        closed_recall_count=0,
        complaint_count=40,
        ymm_avg_complaint_count=60,
        owner_count=2,
        owner_count_confidence=0.9,
        accident_mentioned=False,
        accident_confidence=0.9,
    ),
    "cost_inputs": dict(
        listing_price=15000,
        epa_combined_mpg=32.0,
        vehicle_year=2017,
        vehicle_class="Sedan/Saloon",
        make="Toyota",
        model="Camry",
    ),
    "expected_deal": (73, 93),  # price is below market
    "expected_risk": (64, 84),  # recall penalty pulls risk down
    "expected_cost": (545, 755),
}


# ---------------------------------------------------------------------------
# Case 11: Five owners — owner sub-score = 0, weight redistributed
# Tests that the 5-owner penalty (clip to 0) propagates to final score.
# ---------------------------------------------------------------------------
CASE_11 = {
    "label": "five owners",
    "deal_inputs": dict(
        listing_price=14000,
        local_comps=CIVIC_COMPS,
        national_comps=CIVIC_COMPS,
        days_on_market=40,
        listing_mileage=95000,
        ymm_avg_mileage=70000,
        ymm_avg_price=15000,
    ),
    "risk_inputs": dict(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=20,
        ymm_avg_complaint_count=45,
        owner_count=5,
        owner_count_confidence=0.9,
        accident_mentioned=False,
        accident_confidence=0.9,
    ),
    "cost_inputs": dict(
        listing_price=14000,
        epa_combined_mpg=32.0,
        vehicle_year=2016,
        vehicle_class="Sedan/Saloon",
        make="Honda",
        model="Civic",
    ),
    "expected_deal": (55, 75),
    "expected_risk": (64, 84),  # owner_sub=0 pulls risk down significantly
    "expected_cost": (520, 730),
}


# ---------------------------------------------------------------------------
# Case 12: No LLM signals at all — owner and accident excluded, weights
# redistribute entirely to recall, complaint, RAG (which is also None).
# Only recall and complaint carry the full risk score.
# ---------------------------------------------------------------------------
CASE_12 = {
    "label": "no LLM signals — weight redistribution",
    "deal_inputs": dict(
        listing_price=16000,
        local_comps=CAMRY_COMPS,
        national_comps=CAMRY_COMPS,
        days_on_market=14,
        listing_mileage=60000,
        ymm_avg_mileage=60000,
        ymm_avg_price=18000,
    ),
    "risk_inputs": dict(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=30,
        ymm_avg_complaint_count=60,
        owner_count=None,
        owner_count_confidence=0.0,
        accident_mentioned=None,
        accident_confidence=0.0,
    ),
    "cost_inputs": dict(
        listing_price=16000,
        epa_combined_mpg=32.0,
        vehicle_year=2018,
        vehicle_class="Sedan/Saloon",
        make="Toyota",
        model="Camry",
    ),
    "expected_deal": (59, 79),
    "expected_risk": (78, 98),  # clean car, just no LLM data
    "expected_cost": (570, 780),
}


# ---------------------------------------------------------------------------
# Case 13: Extreme bargain — price far below every comp
# Deal score should be near 100.
# ---------------------------------------------------------------------------
CASE_13 = {
    "label": "extreme bargain pricing",
    "deal_inputs": dict(
        listing_price=5000,
        local_comps=CAMRY_COMPS,
        national_comps=CAMRY_COMPS,
        days_on_market=1,
        listing_mileage=60000,
        ymm_avg_mileage=60000,
        ymm_avg_price=18000,
    ),
    "risk_inputs": dict(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=10,
        ymm_avg_complaint_count=60,
        owner_count=1,
        owner_count_confidence=0.9,
        accident_mentioned=False,
        accident_confidence=0.9,
    ),
    "cost_inputs": dict(
        listing_price=5000,
        epa_combined_mpg=32.0,
        vehicle_year=2015,
        vehicle_class="Sedan/Saloon",
        make="Toyota",
        model="Camry",
    ),
    "expected_deal": (71, 91),
    "expected_risk": (88, 100),
    "expected_cost": (285, 505),
}


# ---------------------------------------------------------------------------
# Case 14: Extreme overpricing — price far above every comp
# Deal score should be near 0.
# ---------------------------------------------------------------------------
CASE_14 = {
    "label": "extreme overpricing",
    "deal_inputs": dict(
        listing_price=50000,
        local_comps=CAMRY_COMPS,
        national_comps=CAMRY_COMPS,
        days_on_market=2,
        listing_mileage=50000,
        ymm_avg_mileage=60000,
        ymm_avg_price=18000,
    ),
    "risk_inputs": dict(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=30,
        ymm_avg_complaint_count=60,
        owner_count=1,
        owner_count_confidence=0.9,
        accident_mentioned=False,
        accident_confidence=0.9,
    ),
    "cost_inputs": dict(
        listing_price=50000,
        epa_combined_mpg=32.0,
        vehicle_year=2022,
        vehicle_class="Sedan/Saloon",
        make="Toyota",
        model="Camry",
    ),
    "expected_deal": (0, 22),
    "expected_risk": (83, 100),  # clean car, just overpriced
    "expected_cost": (1520, 1730),
}


# ---------------------------------------------------------------------------
# Case 15: Worst case everything — all red flags active simultaneously
# Open recalls + accident + 5 owners + high complaints + overpriced.
# Both deal and risk should be in the floor range.
# ---------------------------------------------------------------------------
CASE_15 = {
    "label": "worst case — all red flags",
    "deal_inputs": dict(
        listing_price=35000,
        local_comps=F150_COMPS,
        national_comps=F150_COMPS,
        days_on_market=2,
        listing_mileage=150000,
        ymm_avg_mileage=60000,
        ymm_avg_price=28000,
    ),
    "risk_inputs": dict(
        open_recall_count=3,
        closed_recall_count=0,
        complaint_count=400,
        ymm_avg_complaint_count=120,
        owner_count=5,
        owner_count_confidence=0.9,
        accident_mentioned=True,
        accident_confidence=0.95,
    ),
    "cost_inputs": dict(
        listing_price=35000,
        epa_combined_mpg=20.0,
        vehicle_year=2018,
        vehicle_class="Pickup",
        make="Ford",
        model="F-150",
    ),
    "expected_deal": (0, 22),
    "expected_risk": (0, 30),
    "expected_cost": (1145, 1355),
}


# ---------------------------------------------------------------------------
# Parametrized regression runner
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Cases 16-20 (Phase 2 edge cases, approved by Charan): missing or extreme inputs.
# ---------------------------------------------------------------------------
_BASE_DEAL = dict(
    listing_price=15000,
    local_comps=CIVIC_COMPS,
    national_comps=CIVIC_COMPS,
    days_on_market=15,
    listing_mileage=60000,
    ymm_avg_mileage=65000,
    ymm_avg_price=15000,
)
_BASE_RISK = dict(
    open_recall_count=0,
    closed_recall_count=0,
    complaint_count=30,
    ymm_avg_complaint_count=45,
    owner_count=1,
    owner_count_confidence=0.9,
    accident_mentioned=False,
    accident_confidence=0.9,
)
_BASE_COST = dict(
    listing_price=15000,
    epa_combined_mpg=30.0,
    vehicle_year=2018,
    vehicle_class="Sedan/Saloon",
    make="Honda",
    model="Civic",
)

CASE_16 = {
    "label": "no VIN, no owner or accident info",
    "deal_inputs": _BASE_DEAL,
    "risk_inputs": {
        **_BASE_RISK,
        "owner_count": None,
        "owner_count_confidence": 0.0,
        "accident_mentioned": None,
        "accident_confidence": 0.0,
    },
    "cost_inputs": _BASE_COST,
    "expected_deal": (47, 63),
    "expected_risk": (75, 91),
    "expected_cost": (590, 730),
}

CASE_17 = {
    "label": "rare model, only 3 comps, no complaints",
    "deal_inputs": {
        **_BASE_DEAL,
        "listing_price": 6000,
        "local_comps": SMALL_COMPS,
        "national_comps": SMALL_COMPS,
    },
    "risk_inputs": {**_BASE_RISK, "complaint_count": 0},
    "cost_inputs": {
        **_BASE_COST,
        "listing_price": 6000,
        "epa_combined_mpg": 22.0,
        "vehicle_year": 2008,
        "vehicle_class": None,
        "make": "Saab",
        "model": "9-3",
    },
    "expected_deal": None,
    "expected_risk": (92, 100),
    "expected_cost": (440, 560),
}

CASE_18 = {
    "label": "extreme low price ($2,500 on a $15k car)",
    "deal_inputs": {**_BASE_DEAL, "listing_price": 2500},
    "risk_inputs": _BASE_RISK,
    "cost_inputs": {**_BASE_COST, "listing_price": 2500},
    "expected_deal": (78, 94),
    "expected_risk": (85, 100),
    "expected_cost": (300, 410),
}

CASE_19 = {
    "label": "no comps at all",
    "deal_inputs": {
        **_BASE_DEAL,
        "local_comps": [],
        "national_comps": [],
        "ymm_avg_mileage": 0.0,
        "ymm_avg_price": 0.0,
    },
    "risk_inputs": _BASE_RISK,
    "cost_inputs": _BASE_COST,
    "expected_deal": None,
    "expected_risk": (85, 100),
    "expected_cost": (590, 730),
}

CASE_20 = {
    "label": "poor RAG reliability on an otherwise clean car",
    "deal_inputs": _BASE_DEAL,
    "risk_inputs": {**_BASE_RISK, "rag_reliability_score": 40},
    "cost_inputs": _BASE_COST,
    "expected_deal": (47, 63),
    "expected_risk": (70, 86),
    "expected_cost": (590, 730),
}


ALL_CASES = [
    CASE_1,
    CASE_2,
    CASE_3,
    CASE_4,
    CASE_5,
    CASE_6,
    CASE_7,
    CASE_8,
    CASE_9,
    CASE_10,
    CASE_11,
    CASE_12,
    CASE_13,
    CASE_14,
    CASE_15,
    CASE_16,
    CASE_17,
    CASE_18,
    CASE_19,
    CASE_20,
]


# ---------------------------------------------------------------------------
# Cases 21-50: one input moved at a time from the base car. Their ranges were taken from the
# formulas' output when written (scores +/-4, cost +/-$25), so they catch drift; they are not an
# independent judgement of what the number *should* be. Accepted as-is by the owner on 2026-12-17.
# ---------------------------------------------------------------------------
SWEEP = [
    (
        "cheapest of every comp",
        {"listing_price": 10000},
        {},
        {"listing_price": 10000},
        (82, 90),
        (87, 95),
        (511, 561),
    ),
    (
        "priced at the lowest comp",
        {"listing_price": 11000},
        {},
        {"listing_price": 11000},
        (82, 90),
        (87, 95),
        (536, 586),
    ),
    (
        "priced at the median",
        {"listing_price": 15000},
        {},
        {"listing_price": 15000},
        (51, 59),
        (87, 95),
        (633, 683),
    ),
    (
        "priced above every comp",
        {"listing_price": 19500},
        {},
        {"listing_price": 19500},
        (12, 20),
        (87, 95),
        (742, 792),
    ),
    ("listed today", {"days_on_market": 0}, {}, {}, (46, 54), (87, 95), (633, 683)),
    ("stale listing, 120 days", {"days_on_market": 120}, {}, {}, (58, 66), (87, 95), (633, 683)),
    ("very low mileage", {"listing_mileage": 9000}, {}, {}, (57, 65), (87, 95), (633, 683)),
    ("very high mileage", {"listing_mileage": 210000}, {}, {}, (43, 51), (87, 95), (633, 683)),
    (
        "exactly five comps",
        {"local_comps": CIVIC_COMPS[:5], "national_comps": CIVIC_COMPS[:5]},
        {},
        {},
        (26, 34),
        (87, 95),
        (633, 683),
    ),
    (
        "four comps is not enough",
        {"local_comps": CIVIC_COMPS[:4], "national_comps": CIVIC_COMPS[:4]},
        {},
        {},
        None,
        (87, 95),
        (633, 683),
    ),
    ("one open recall", {}, {"open_recall_count": 1}, {}, (51, 59), (83, 91), (633, 683)),
    ("four open recalls", {}, {"open_recall_count": 4}, {}, (51, 59), (71, 79), (633, 683)),
    ("many closed recalls", {}, {"closed_recall_count": 6}, {}, (51, 59), (87, 95), (633, 683)),
    (
        "complaints at twice typical",
        {},
        {"complaint_count": 90},
        {},
        (51, 59),
        (69, 77),
        (633, 683),
    ),
    (
        "complaints at five times typical",
        {},
        {"complaint_count": 225},
        {},
        (51, 59),
        (69, 77),
        (633, 683),
    ),
    (
        "no complaint baseline",
        {},
        {"ymm_avg_complaint_count": None},
        {},
        (51, 59),
        (96, 100),
        (633, 683),
    ),
    ("two owners", {}, {"owner_count": 2}, {}, (51, 59), (82, 90), (633, 683)),
    ("five owners", {}, {"owner_count": 5}, {}, (51, 59), (67, 75), (633, 683)),
    (
        "five owners but unsure",
        {},
        {"owner_count": 5, "owner_count_confidence": 0.2},
        {},
        (51, 59),
        (85, 93),
        (633, 683),
    ),
    ("accident mentioned", {}, {"accident_mentioned": True}, {}, (51, 59), (66, 74), (633, 683)),
    (
        "accident mentioned but unsure",
        {},
        {"accident_mentioned": True, "accident_confidence": 0.2},
        {},
        (51, 59),
        (84, 92),
        (633, 683),
    ),
    (
        "strong reliability signal",
        {},
        {"rag_reliability_score": 95},
        {},
        (51, 59),
        (88, 96),
        (633, 683),
    ),
    (
        "worst case on every safety input",
        {},
        {
            "open_recall_count": 5,
            "complaint_count": 300,
            "owner_count": 6,
            "accident_mentioned": True,
            "rag_reliability_score": 10,
        },
        {},
        (51, 59),
        (8, 16),
        (633, 683),
    ),
    (
        "thirsty truck, long commute",
        {},
        {},
        {
            "epa_combined_mpg": 15.0,
            "user_monthly_miles": 2500,
            "vehicle_class": "Pickup",
            "make": "Ford",
            "model": "F-150",
        },
        (51, 59),
        (87, 95),
        (1111, 1161),
    ),
    (
        "efficient hybrid, short commute",
        {},
        {},
        {"epa_combined_mpg": 52.0, "user_monthly_miles": 400, "make": "Toyota", "model": "Prius"},
        (51, 59),
        (87, 95),
        (532, 582),
    ),
    ("young driver", {}, {}, {"user_age_bracket": "18-24"}, (51, 59), (87, 95), (705, 755)),
    ("middle aged driver", {}, {}, {"user_age_bracket": "45-54"}, (51, 59), (87, 95), (627, 677)),
    ("expensive gas", {}, {}, {"gas_price": 5.5}, (51, 59), (87, 95), (713, 763)),
    ("twenty year old car", {}, {}, {"vehicle_year": 2006}, (51, 59), (87, 95), (595, 645)),
    (
        "luxury sports car",
        {"listing_price": 45000},
        {},
        {
            "listing_price": 45000,
            "epa_combined_mpg": 19.0,
            "vehicle_year": 2020,
            "vehicle_class": "Coupe",
            "make": "Chevrolet",
            "model": "Corvette",
        },
        (12, 20),
        (87, 95),
        (1489, 1539),
    ),
]
ALL_CASES += [
    {
        "label": label,
        "deal_inputs": {**_BASE_DEAL, **d},
        "risk_inputs": {**_BASE_RISK, **r},
        "cost_inputs": {**_BASE_COST, **c},
        "expected_deal": deal,
        "expected_risk": risk,
        "expected_cost": cost,
    }
    for label, d, r, c, deal, risk, cost in SWEEP
]


@pytest.mark.parametrize("case", ALL_CASES, ids=[c["label"] for c in ALL_CASES])
def test_scoring_regression(case):
    results = score_all(case)
    deal = results["deal"]
    risk = results["risk"]
    cost = results["cost"]

    # Deal score
    if case["expected_deal"] is None:
        assert deal.score is None, (
            f"[{case['label']}] expected deal score None (insufficient data) but got {deal.score}"
        )
    else:
        low, high = case["expected_deal"]
        assert_in_range(deal.score, low, high, f"[{case['label']}] deal score")

    # Risk score
    low, high = case["expected_risk"]
    assert_in_range(risk.score, low, high, f"[{case['label']}] risk score")

    # Monthly cost
    low, high = case["expected_cost"]
    assert_in_range(cost.total, low, high, f"[{case['label']}] monthly cost")


# Direction checks: these need no chosen numbers, only that the formulas push the right way.
@pytest.mark.parametrize(
    "kind, field, values, higher_is",
    [
        ("deal", "listing_price", [9000, 12000, 15000, 18000, 21000], "worse"),
        ("deal", "listing_mileage", [10000, 40000, 70000, 120000, 200000], "worse"),
        ("risk", "open_recall_count", [0, 1, 2, 4, 8], "worse"),
        ("risk", "complaint_count", [0, 20, 45, 90, 400], "worse"),
        ("risk", "owner_count", [1, 2, 3, 5, 8], "worse"),
        ("risk", "rag_reliability_score", [10, 40, 60, 80, 100], "better"),
        ("cost", "listing_price", [3000, 8000, 15000, 30000, 60000], "dearer"),
        ("cost", "epa_combined_mpg", [12.0, 20.0, 30.0, 40.0, 55.0], "cheaper"),
        ("cost", "user_monthly_miles", [100, 500, 1200, 2000, 4000], "dearer"),
    ],
)
def test_each_input_moves_its_score_the_right_way(kind, field, values, higher_is):
    fn, base = {
        "deal": (deal_score, _BASE_DEAL),
        "risk": (risk_score, _BASE_RISK),
        "cost": (monthly_cost, _BASE_COST),
    }[kind]
    out = [fn(**{**base, field: v}) for v in values]
    numbers = [o.total if kind == "cost" else o.score for o in out]
    ascending = higher_is in ("better", "dearer")
    assert numbers == sorted(numbers, reverse=not ascending)
    assert numbers[0] != numbers[-1]
