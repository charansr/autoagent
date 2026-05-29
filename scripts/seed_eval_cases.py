"""
Dev seed script — inserts 5 golden eval cases into eval_cases table.

Each case is a frozen snapshot of a real Craigslist listing with human-annotated
expected score ranges. The pytest CI suite in Phase 2 runs the scoring engine
against these rows and fails if outputs fall outside expected ranges.

Expected score ranges are set based on the PRD scoring formula logic, not
computed values — they express intent. Tighten them in Phase 2 once the engine
produces real numbers.

Run from the project root:
    python scripts/seed_eval_cases.py
"""
import asyncio
import json
import os
from dotenv import load_dotenv
import asyncpg

load_dotenv()

EVAL_CASES = [
    # ------------------------------------------------------------------
    # Case 1: 2018 Toyota Camry LE — accident disclosed, below-market price
    # Source: https://sfbay.craigslist.org/eby/cto/d/hayward-2018-toyota-camry-le-miles/7936967076.html
    #
    # Deal score reasoning: $14,700 is below the typical 2019 Camry comp
    # range ($15k-$22k in our seed data). Price percentile should be
    # favourable → deal score in the 55–75 range.
    #
    # Risk score reasoning: "Car had light accident before" → LLM sets
    # accident_mentioned=True. PRD formula applies -80pt accident penalty.
    # No VIN in listing → YMM fallback, no decode_vin call.
    # Expected risk score: 20–45 (accident penalty dominates).
    # ------------------------------------------------------------------
    {
        "listing_snapshot_json": {
            "url": "https://sfbay.craigslist.org/eby/cto/d/hayward-2018-toyota-camry-le-miles/7936967076.html",
            "platform": "craigslist",
            "title": "2018 Toyota Camry LE 76,000 Miles",
            "price": 14700.0,
            "year": 2018,
            "make": "Toyota",
            "model": "Camry",
            "mileage": 76000,
            "description": (
                "2018 Toyota Camry LE with Only 76,000 Miles Sedan 4 Door 4-Cyl, Hybrid. "
                "Automatic transmission, power steering, Bluetooth connectivity, air conditioning, "
                "backup camera, LED headlamps, and heated seats. "
                "Runs Great Very Clean. Car had light accident before. Title available."
            ),
        },
        "expected_deal_score_range": [55, 75],
        "expected_risk_score_range": [20, 45],
        "expected_cost_range": [380, 520],
        "expected_top_risk_factors": ["accident_history"],
        "notes": (
            "Accident-disclosed case. accident_mentioned=True should trigger the PRD accident "
            "penalty and pull risk score below 45. No VIN in listing — tests YMM fallback path. "
            "Deal score should remain moderate-good since price is below typical Camry comps. "
            "If risk score is above 45, the accident penalty weight is not applying correctly."
        ),
    },

    # ------------------------------------------------------------------
    # Case 2: 2019 Honda Civic LX — high mileage, real VIN, dealer listing
    # Source: https://sfbay.craigslist.org/eby/ctd/d/fremont-2019-honda-civic-lx-sedan-4d/7936074083.html
    #
    # Deal score reasoning: 106,620 miles is very high for a 2019. The
    # mileage-adjusted price deviation sub-score (15% weight) will pull
    # down from the raw price percentile. Expect mid-range deal score.
    #
    # Risk score reasoning: No accident mentioned. VIN 2HGFC2F62KH526963
    # is available → decode_vin runs, get_complaints + get_recalls fire
    # for 2019 Civic. High mileage is a risk signal.
    # Expected risk score: 45–65.
    # ------------------------------------------------------------------
    {
        "listing_snapshot_json": {
            "url": "https://sfbay.craigslist.org/eby/ctd/d/fremont-2019-honda-civic-lx-sedan-4d/7936074083.html",
            "platform": "craigslist",
            "title": "2019 Honda Civic LX Sedan 4D",
            "price": 13499.0,
            "year": 2019,
            "make": "Honda",
            "model": "Civic",
            "mileage": 106620,
            "description": (
                "2019 Honda Civic LX Sedan. VIN: 2HGFC2F62KH526963. "
                "4-CYL, I-VTEC, 2.0 LITER engine, automatic transmission, front-wheel drive. "
                "Gray exterior. Adaptive cruise control, lane departure warning, backup camera. "
                "106,620 miles. BMG Auto Sales, Fremont CA. Financing available. "
                "Warranties and trade-in options available."
            ),
        },
        "expected_deal_score_range": [45, 65],
        "expected_risk_score_range": [45, 65],
        "expected_cost_range": [340, 480],
        "expected_top_risk_factors": [],
        "notes": (
            "High-mileage VIN case. Tests the VIN decode path — 2HGFC2F62KH526963 is a real "
            "2019 Civic VIN. Both deal score and risk score should land mid-range: the price is "
            "reasonable but 106k miles on a 2019 is above average and depresses the "
            "mileage-adjusted sub-score. If deal score is above 65, the mileage adjustment "
            "is not weighting correctly."
        ),
    },

    # ------------------------------------------------------------------
    # Case 3: 2020 Ford F-150 4x4 XLT — original owner, no accidents, low mileage
    # Source: https://sfbay.craigslist.org/sby/cto/d/gilroy-2020-ford-150-4x4-xlt/7936671485.html
    #
    # Deal score reasoning: $29,300 at 35,680 miles. F-150 comps in our
    # seed data are $22k-$35k for 2020. Price sits in the middle-upper
    # range — not a screaming deal but not overpriced.
    #
    # Risk score reasoning: Original owner, clean title, explicit "no
    # accidents, no engine issues, no transmission problems". No VIN in
    # listing → YMM fallback. 2020 F-150 has real NHTSA complaints for
    # the 10R80 transmission but none mentioned by seller.
    # Expected risk score: 55–75.
    # ------------------------------------------------------------------
    {
        "listing_snapshot_json": {
            "url": "https://sfbay.craigslist.org/sby/cto/d/gilroy-2020-ford-150-4x4-xlt/7936671485.html",
            "platform": "craigslist",
            "title": "2020 Ford F-150 4x4 XLT",
            "price": 29300.0,
            "year": 2020,
            "make": "Ford",
            "model": "F-150",
            "mileage": 35680,
            "description": (
                "2020 Ford F-150 4x4 with V6 3.5L EcoBoost engine, up for sale by the original owner. "
                "The truck has 35,000 miles and is in great condition with no accidents, no engine issues, "
                "and no transmission problems. I recently paid off the loan, have the clean title in hand "
                "and decided to sell. Priced to sell at $29,300. White. Automatic. 4WD. Gas."
            ),
        },
        "expected_deal_score_range": [40, 60],
        "expected_risk_score_range": [55, 75],
        "expected_cost_range": [620, 820],
        "expected_top_risk_factors": [],
        "notes": (
            "Clean, low-mileage truck at fair market price. No accident, original owner. "
            "No VIN — tests YMM fallback. Deal score should be mid-range (not a deal, not overpriced). "
            "Risk score elevated by F-150 NHTSA complaint volume for this model year even though "
            "the seller reports no issues — complaint_count from NHTSA API will still be non-zero. "
            "If risk score is above 75, check that NHTSA complaints are being factored in."
        ),
    },

    # ------------------------------------------------------------------
    # Case 4: 2015 Chevrolet Silverado 1500 — clean, low mileage for age, fair price
    # Source: https://sfbay.craigslist.org/pen/cto/d/san-carlos-2015-chevrolet-silverado/7937318694.html
    #
    # Deal score reasoning: $20,300 at 71,000 miles for a 2015. Silverado
    # comps in our seed are $22k-$35k for 2020, so no direct comp overlap.
    # Low confidence disclosure likely. Mid deal score.
    #
    # Risk score reasoning: No accident mentioned, clean title, no red
    # flags in description. 2015 Silverados have some NHTSA recall history.
    # Expected risk score: 55–75.
    # ------------------------------------------------------------------
    {
        "listing_snapshot_json": {
            "url": "https://sfbay.craigslist.org/pen/cto/d/san-carlos-2015-chevrolet-silverado/7937318694.html",
            "platform": "craigslist",
            "title": "2015 Chevrolet Silverado 1500 Crew Cab LT Pickup 4x4 with 71k Miles",
            "price": 20300.0,
            "year": 2015,
            "make": "Chevrolet",
            "model": "Silverado 1500",
            "mileage": 71000,
            "description": (
                "Clean and reliable 2015 Chevy Silverado 1500 Crew Cab LT with only 71,000 miles. "
                "White paint, gray interior, 5 3/4-foot bed, crew cab. "
                "Power windows and locks, climate control, Bluetooth, backup camera, alloy wheels, towing. "
                "Strong engine and smooth transmission. Clean title. "
                "Great for work, family, or daily use."
            ),
        },
        "expected_deal_score_range": [45, 65],
        "expected_risk_score_range": [55, 75],
        "expected_cost_range": [520, 700],
        "expected_top_risk_factors": [],
        "notes": (
            "Clean, straightforward case with no strong signals in either direction. "
            "No VIN — tests YMM fallback. 2015 Silverado YMM has no matching comps in the seed "
            "data (seed only has 2020 F-150), so deal score will likely trigger the "
            "low-confidence disclosure (< 5 comps). Verifies that code path works correctly. "
            "Risk score should be moderate — no accident, no admission of issues."
        ),
    },

    # ------------------------------------------------------------------
    # Case 5: 2007 Chevrolet Corvette — real VIN, clean Carfax, low mileage
    # Source: https://sfbay.craigslist.org/eby/ctd/d/albany-2007-chevrolet-corvette/7936183425.html
    #
    # Deal score reasoning: $23,900 at 50,968 miles. No Corvette comps in
    # our seed data → low confidence disclosure. Can't compute a real
    # percentile. This tests the "insufficient comps" edge case.
    #
    # Risk score reasoning: VIN 1G1YY36U675123167 available → decode_vin
    # runs. Clean Carfax, no accidents, low mileage for a 2007.
    # 2007 Corvettes have known headlight control module and fuel pressure
    # regulator recall history — NHTSA will return real data.
    # Expected risk score: 55–75.
    # ------------------------------------------------------------------
    {
        "listing_snapshot_json": {
            "url": "https://sfbay.craigslist.org/eby/ctd/d/albany-2007-chevrolet-corvette/7936183425.html",
            "platform": "craigslist",
            "title": "2007 Chevrolet Corvette Convertible Burgundy/Beige Auto 50K Mi Loaded",
            "price": 23900.0,
            "year": 2007,
            "make": "Chevrolet",
            "model": "Corvette",
            "mileage": 50968,
            "description": (
                "2007 Chevrolet Corvette Convertible. VIN: 1G1YY36U675123167. "
                "Z51 Package, Magnetic Selective Ride Control, Power-Folding Top, Head-Up-Display. "
                "Automatic transmission with paddle shifters. Burgundy exterior, beige leather. "
                "Custom exhaust, chrome wheels, navigation, heated seats, cruise control. "
                "Clean Title, Clean Carfax History, No Accident. Drives perfect. "
                "50,968 miles. EKE Motorsports Inc, El Cerrito CA. Financing and trade-ins available."
            ),
        },
        "expected_deal_score_range": [45, 65],
        "expected_risk_score_range": [55, 75],
        "expected_cost_range": [580, 780],
        "expected_top_risk_factors": [],
        "notes": (
            "VIN decode case on a sports car. VIN 1G1YY36U675123167 is a real 2007 Corvette — "
            "decode_vin should return vehicle_class='Convertible', engine displacement data, etc. "
            "No Corvette comps in the seed data → deal score should trigger low-confidence path "
            "('insufficient comps' disclosure). Verifies that edge case is handled gracefully "
            "rather than crashing or producing a misleading score."
        ),
    },
]


async def seed():
    pool = await asyncpg.create_pool(dsn=os.environ["DATABASE_URL"])
    inserted = 0

    async with pool.acquire() as conn:
        for case in EVAL_CASES:
            await conn.execute(
                """
                INSERT INTO eval_cases
                    (listing_snapshot_json,
                     expected_deal_score_range,
                     expected_risk_score_range,
                     expected_cost_range,
                     expected_top_risk_factors,
                     notes)
                VALUES ($1, $2, $3, $4, $5, $6)
                """,
                json.dumps(case["listing_snapshot_json"]),
                json.dumps(case["expected_deal_score_range"]),
                json.dumps(case["expected_risk_score_range"]),
                json.dumps(case["expected_cost_range"]),
                json.dumps(case["expected_top_risk_factors"]),
                case["notes"],
            )
            inserted += 1
            snap = case["listing_snapshot_json"]
            print(
                f"  inserted: {snap['year']} {snap['make']} {snap['model']} "
                f"| ${snap['price']:,.0f} | {snap['mileage']:,} mi"
            )

    await pool.close()
    print(f"\nDone — {inserted} eval cases inserted into eval_cases.")


if __name__ == "__main__":
    asyncio.run(seed())
