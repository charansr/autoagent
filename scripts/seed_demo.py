"""Demo data for local runs, screenshots and end-to-end tests: one user with three saved cars.
The cars are invented; their scores come from the real scoring functions.

    DATABASE_URL=postgresql://postgres:postgres@localhost:54329/autoagent PYTHONPATH=. python scripts/seed_demo.py
"""

import asyncio
import uuid

import asyncpg

from app.config import get_settings
from app.repositories.listing_repository import ListingRepository
from app.repositories.saved_listings_repository import SavedListingsRepository
from app.repositories.scores_repository import ScoresRepository
from scoring.cost import monthly_cost
from scoring.deal_score import deal_score
from scoring.risk_score import risk_score

EMAIL = "demo@example.com"
# (year, make, model, price, miles, mpg, comparable prices, open recalls, complaints, typical, owners, accident)
CARS = [
    (2015, "Honda", "Civic", 9400, 86_500, 32.0, [9800, 10400, 10900, 11200, 11900, 12400], 0, 180, 260, 1, False),
    (2013, "Toyota", "Camry", 9900, 122_000, 28.0, [8200, 8700, 9100, 9600, 10100, 10800], 1, 310, 290, 2, False),
    (2016, "Ford", "Focus", 7200, 74_000, 30.0, [6100, 6600, 6900, 7000, 7400, 7900], 2, 900, 520, 3, True),
]  # fmt: skip


async def main() -> None:
    settings = get_settings()
    if "localhost" not in settings.DATABASE_URL:
        raise SystemExit("seed_demo only writes to a local database")
    pool = await asyncpg.create_pool(settings.DATABASE_URL, min_size=1, max_size=2)
    user_id = str(uuid.uuid5(uuid.NAMESPACE_URL, EMAIL))  # the id dev_auth issues for this email
    for table in ("feedback", "copilot_turns", "saved_listings", "alerts", "user_preferences"):
        await pool.execute(f"DELETE FROM {table} WHERE user_id = $1::uuid", user_id)
    await pool.execute(
        "INSERT INTO users (id, email, zip_code, age_bracket, monthly_mileage_est) "
        "VALUES ($1::uuid, $2, '94568', '25-34', 1000) ON CONFLICT (id) DO NOTHING",
        user_id,
        EMAIL,
    )
    listings, scores, saved = (
        ListingRepository(pool),
        ScoresRepository(pool),
        SavedListingsRepository(pool),
    )
    for (
        year,
        make,
        model,
        price,
        miles,
        mpg,
        comps,
        recalls,
        complaints,
        typical,
        owners,
        accident,
    ) in CARS:
        listing = await listings.create(
            url=f"https://www.craigslist.org/view/d/demo-{year}-{make}-{model}".lower(),
            platform="craigslist", title=f"{year} {make} {model}", price=price, year=year,
            make=make, model=model, mileage=miles,
            description=f"Demo listing. {owners} owner(s). {'Minor accident repaired.' if accident else 'No accidents.'}",
        )  # fmt: skip
        deal = deal_score(price, comps, comps, 14, miles, 95_000, sum(comps) / len(comps))
        risk = risk_score(recalls, 1, complaints, typical, owners, 0.9, accident, 0.9)
        cost = monthly_cost(price, mpg, year, None, make, model, 1000, "25-34")
        # Rebuilt each run so an earlier run's cached explanation can't change what a test sees.
        await pool.execute("DELETE FROM scores WHERE listing_id = $1::uuid", listing.id)
        await scores.create(
            listing.id, deal.score, risk.score, cost.total,
            {
                "deal": {"score": deal.score, "low_confidence": deal.low_confidence},
                "risk": {"score": risk.score, "excluded": risk.excluded},
                "cost": {
                    "total": cost.total, "loan_payment": cost.loan_payment, "fuel_cost": cost.fuel_cost,
                    "insurance_monthly": cost.insurance_monthly,
                    "maintenance_monthly": cost.maintenance_monthly,
                    "depreciation_monthly": cost.depreciation_monthly,
                },
                "inputs": {"comp_count": len(comps), "vin_decoded": False, "complaint_count": complaints},
            },
        )  # fmt: skip
        await saved.save(user_id, listing.id)
    await pool.close()
    print(
        f"seeded {len(CARS)} saved cars for {EMAIL} (any password of 6+ characters with dev_auth)"
    )


if __name__ == "__main__":
    asyncio.run(main())
