from dataclasses import dataclass
from datetime import date

# Rates are maintained by hand. The caller passes a live state gas price when it has one.
ANNUAL_LOAN_RATE = 0.0850  # Federal Reserve average for used-car loans, 2025
DOWN_PAYMENT = 0.10
LOAN_MONTHS = 60
GAS_PRICE_PER_GALLON = 3.50  # national average, USD

# Insurance base monthly rate by vehicle class.
# Keys are the strings NHTSA's VIN decoder returns as "Body Class".
INSURANCE_BASE_RATE: dict[str, float] = {
    "Sedan/Saloon": 120.0,
    "Sport Utility Vehicle (SUV) / Multi-Purpose Vehicle (MPV)": 140.0,
    "Pickup": 130.0,
    "Hatchback/Liftback/Notchback": 115.0,
    "Convertible/Cabriolet": 150.0,
    "Coupe": 145.0,
    "Van": 125.0,
    "Wagon": 120.0,
}
INSURANCE_BASE_RATE_DEFAULT = 130.0  # fallback when vehicle_class is unknown

# Insurance multiplier by driver age.
AGE_FACTOR: dict[str, float] = {
    "18-24": 1.6,
    "25-34": 1.1,
    "35-44": 1.0,
    "45-54": 0.95,
    "55-64": 0.95,
    "65+": 1.05,
}
AGE_FACTOR_DEFAULT = 1.0

# Average annual maintenance cost by (make, model), from public aggregated data.
MAINTENANCE_ANNUAL: dict[tuple[str, str], float] = {
    ("Honda", "Civic"): 400.0,
    ("Toyota", "Camry"): 400.0,
    ("Ford", "F-150"): 700.0,
    ("Chevrolet", "Silverado 1500"): 700.0,
    ("Honda", "Accord"): 450.0,
    ("Toyota", "Corolla"): 380.0,
    ("Nissan", "Altima"): 500.0,
    ("Chevrolet", "Corvette"): 650.0,
}
MAINTENANCE_ANNUAL_DEFAULT = 550.0

# Share of its value a car loses per year, by age (approximates published curves).
DEPRECIATION_RATE: dict[int, float] = {
    1: 0.20,
    2: 0.15,
    3: 0.12,
    4: 0.10,
    5: 0.10,
}
DEPRECIATION_RATE_DEFAULT_MIDDLE = 0.07  # years 6–10
DEPRECIATION_RATE_DEFAULT_OLD = 0.04  # years 11+


def _depreciation_rate(vehicle_age: int) -> float:
    if vehicle_age <= 0:
        return DEPRECIATION_RATE[1]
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
    user_monthly_miles: float = 1200.0,
    user_age_bracket: str | None = None,
    annual_rate: float = ANNUAL_LOAN_RATE,
    gas_price: float = GAS_PRICE_PER_GALLON,
) -> MonthlyCostResult:
    """What the car really costs per month: loan, fuel, insurance, maintenance and depreciation.
    Every component is an estimate, not a quote."""
    # Fixed-rate amortisation: payment = P * r(1+r)^n / ((1+r)^n - 1), with r per month.
    principal = listing_price * (1 - DOWN_PAYMENT)
    r = annual_rate / 12
    factor = (1 + r) ** LOAN_MONTHS
    loan_payment = principal * (r * factor) / (factor - 1)

    mpg = epa_combined_mpg if epa_combined_mpg > 0 else 25.0
    fuel_cost = (user_monthly_miles / mpg) * gas_price

    base_rate = INSURANCE_BASE_RATE.get(vehicle_class or "", INSURANCE_BASE_RATE_DEFAULT)
    insurance_monthly = base_rate * AGE_FACTOR.get(user_age_bracket or "", AGE_FACTOR_DEFAULT)

    # Routine upkeep only; the chance of unexpected repairs is what the Risk Score is about.
    maintenance_monthly = MAINTENANCE_ANNUAL.get((make, model), MAINTENANCE_ANNUAL_DEFAULT) / 12

    # Based on the asking price, not the original MSRP: the buyer only loses value from here on.
    vehicle_age = max(date.today().year - vehicle_year, 0)
    depreciation_monthly = (listing_price * _depreciation_rate(vehicle_age)) / 12

    total = (
        loan_payment + fuel_cost + insurance_monthly + maintenance_monthly + depreciation_monthly
    )

    return MonthlyCostResult(
        total=round(total, 2),
        loan_payment=round(loan_payment, 2),
        fuel_cost=round(fuel_cost, 2),
        insurance_monthly=round(insurance_monthly, 2),
        maintenance_monthly=round(maintenance_monthly, 2),
        depreciation_monthly=round(depreciation_monthly, 2),
    )
