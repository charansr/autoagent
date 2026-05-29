from dataclasses import dataclass
from datetime import date


# ---------------------------------------------------------------------------
# Hardcoded rates — updated manually in v1, automated in v2.
#
# ANNUAL_LOAN_RATE: Federal Reserve average used car loan rate (as of 2025).
# GAS_PRICE: National average per gallon (EIA, updated monthly in v2).
# ---------------------------------------------------------------------------
ANNUAL_LOAN_RATE = 0.0850       # 8.50% — Fed avg used car rate, 2025
GAS_PRICE_PER_GALLON = 3.50     # national average, USD

# Insurance base monthly rate by vehicle class.
# Seeded from public rate factor tables. This is an estimate, not a quote.
# vehicle_class strings match what NHTSA vPIC returns in the "Body Class" field.
INSURANCE_BASE_RATE: dict[str, float] = {
    "Sedan/Saloon":             120.0,
    "Sport Utility Vehicle (SUV) / Multi-Purpose Vehicle (MPV)": 140.0,
    "Pickup":                   130.0,
    "Hatchback/Liftback/Notchback": 115.0,
    "Convertible/Cabriolet":    150.0,
    "Coupe":                    145.0,
    "Van":                      125.0,
    "Wagon":                    120.0,
}
INSURANCE_BASE_RATE_DEFAULT = 130.0     # fallback when vehicle_class is unknown

# Insurance multiplier by user age bracket.
# Younger drivers pay more — this is the actuarial age factor.
AGE_FACTOR: dict[str, float] = {
    "18-24": 1.6,
    "25-34": 1.1,
    "35-44": 1.0,
    "45-54": 0.95,
    "55-64": 0.95,
    "65+":   1.05,
}
AGE_FACTOR_DEFAULT = 1.0

# YMM average annual maintenance cost, seeded from public aggregated data.
# Key is (make, model) — year ignored in v1 (not enough granularity in seed data).
# v2 replaces this with RepairPal per-YMM API data.
MAINTENANCE_ANNUAL: dict[tuple[str, str], float] = {
    ("Honda",      "Civic"):          400.0,
    ("Toyota",     "Camry"):          400.0,
    ("Ford",       "F-150"):          700.0,
    ("Chevrolet",  "Silverado 1500"): 700.0,
    ("Honda",      "Accord"):         450.0,
    ("Toyota",     "Corolla"):        380.0,
    ("Nissan",     "Altima"):         500.0,
    ("Chevrolet",  "Corvette"):       650.0,
}
MAINTENANCE_ANNUAL_DEFAULT = 550.0      # fallback for unknown YMMs

# Annual depreciation rate by vehicle age.
# Approximates KBB depreciation curves from public data.
# Year 1 loses 20%, year 2 loses 15%, etc. Older cars depreciate slowly.
DEPRECIATION_RATE: dict[int, float] = {
    1:  0.20,
    2:  0.15,
    3:  0.12,
    4:  0.10,
    5:  0.10,
}
DEPRECIATION_RATE_DEFAULT_MIDDLE = 0.07    # years 6–10
DEPRECIATION_RATE_DEFAULT_OLD    = 0.04    # years 11+


def _depreciation_rate(vehicle_age: int) -> float:
    if vehicle_age <= 0:
        return DEPRECIATION_RATE[1]   # brand new (age 0) uses year-1 rate
    if vehicle_age in DEPRECIATION_RATE:
        return DEPRECIATION_RATE[vehicle_age]
    if vehicle_age <= 10:
        return DEPRECIATION_RATE_DEFAULT_MIDDLE
    return DEPRECIATION_RATE_DEFAULT_OLD


@dataclass
class MonthlyCostResult:
    total: float
    loan_payment: float
    fuel_cost: float
    insurance_monthly: float
    maintenance_monthly: float
    depreciation_monthly: float


def monthly_cost(
    listing_price: float,
    epa_combined_mpg: float,
    vehicle_year: int,
    vehicle_class: str | None,
    make: str,
    model: str,
    user_monthly_miles: float = 1200.0,     # default if user hasn't set it
    user_age_bracket: str | None = None,
    annual_rate: float = ANNUAL_LOAN_RATE,
    gas_price: float = GAS_PRICE_PER_GALLON,
) -> MonthlyCostResult:

    # -----------------------------------------------------------------------
    # Component 1: Loan Payment — the amortisation formula.
    #
    # You borrow 90% of the listing price (10% down payment assumed).
    # The amortisation formula computes the fixed monthly payment that
    # pays off both principal AND interest over n=60 months.
    #
    # loan_payment = P * (r * (1+r)^n) / ((1+r)^n - 1)
    #
    # Where:
    #   P = principal (what you borrowed)
    #   r = monthly interest rate (annual rate / 12)
    #   n = number of payments (60)
    #
    # Why this formula? It's derived from the present value of an annuity.
    # Each month you pay interest on the remaining balance AND a slice of
    # principal. Early payments are mostly interest; later payments are
    # mostly principal. The formula gives the one fixed payment that makes
    # this work out to exactly $0 balance at month 60.
    #
    # Example: $20,000 car, 8.5% rate, 60 months:
    #   P = 18,000, r = 0.007083, n = 60
    #   payment = 18,000 * (0.007083 * 1.007083^60) / (1.007083^60 - 1)
    #           ≈ $369/month
    # -----------------------------------------------------------------------
    principal = listing_price * 0.90
    r = annual_rate / 12
    n = 60
    factor = (1 + r) ** n
    loan_payment = principal * (r * factor) / (factor - 1)

    # -----------------------------------------------------------------------
    # Component 2: Fuel Cost.
    #
    # Pure division: gallons used per month * cost per gallon.
    # EPA combined MPG is the number NHTSA/fueleconomy.gov publishes.
    # In v1 we use a hardcoded national average gas price.
    # In v2 this pulls state-level EIA data based on the user's zip code.
    #
    # If MPG is missing (rare YMM or EV), we use 25 as a neutral default
    # rather than crashing. EVs are out of scope for v1.
    # -----------------------------------------------------------------------
    mpg = epa_combined_mpg if epa_combined_mpg > 0 else 25.0
    fuel_cost = (user_monthly_miles / mpg) * gas_price

    # -----------------------------------------------------------------------
    # Component 3: Insurance Estimate.
    #
    # Two-factor lookup: vehicle class * age bracket multiplier.
    # This is NOT a real quote — it's an order-of-magnitude estimate.
    # The base rate reflects typical monthly premiums by body type.
    # The age factor adjusts for actuarial risk by driver age.
    #
    # vehicle_class comes from NHTSA vPIC "Body Class" field (decoded from VIN).
    # If no VIN was provided, vehicle_class is None and we use the default rate.
    # -----------------------------------------------------------------------
    base_rate = INSURANCE_BASE_RATE.get(vehicle_class or "", INSURANCE_BASE_RATE_DEFAULT)
    age_factor = AGE_FACTOR.get(user_age_bracket or "", AGE_FACTOR_DEFAULT)
    insurance_monthly = base_rate * age_factor

    # -----------------------------------------------------------------------
    # Component 4: Maintenance Estimate.
    #
    # Average annual maintenance cost divided by 12.
    # "Maintenance" here means routine costs: oil changes, tires, brakes,
    # filters — NOT unexpected repairs (those are captured by Risk Score).
    # Data is seeded from aggregated public sources (YourMechanic, AAA reports).
    # v2 replaces this with RepairPal's per-YMM API.
    # -----------------------------------------------------------------------
    annual_maintenance = MAINTENANCE_ANNUAL.get((make, model), MAINTENANCE_ANNUAL_DEFAULT)
    maintenance_monthly = annual_maintenance / 12

    # -----------------------------------------------------------------------
    # Component 5: Depreciation.
    #
    # How much value does this car lose each month?
    # We use the current listing price as the base, not the original MSRP,
    # because we care about future loss from the buyer's perspective.
    #
    # vehicle_age = how many years old the car is right now.
    # depreciation_rate = the % of current value lost this year (from table above).
    # annual_depreciation = listing_price * rate
    # depreciation_monthly = annual / 12
    #
    # A new car loses 20% in year 1 (the "drive it off the lot" effect).
    # By year 10+ it's only losing 4%/year — most depreciation has already happened.
    # -----------------------------------------------------------------------
    current_year = date.today().year
    vehicle_age = max(current_year - vehicle_year, 0)
    rate = _depreciation_rate(vehicle_age)
    depreciation_monthly = (listing_price * rate) / 12

    total = (
        loan_payment
        + fuel_cost
        + insurance_monthly
        + maintenance_monthly
        + depreciation_monthly
    )

    return MonthlyCostResult(
        total=round(total, 2),
        loan_payment=round(loan_payment, 2),
        fuel_cost=round(fuel_cost, 2),
        insurance_monthly=round(insurance_monthly, 2),
        maintenance_monthly=round(maintenance_monthly, 2),
        depreciation_monthly=round(depreciation_monthly, 2),
    )
