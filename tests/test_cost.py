import pytest
from scoring.cost import monthly_cost, MonthlyCostResult, ANNUAL_LOAN_RATE


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------

def test_returns_all_components():
    # All five components should be positive for a normal input.
    result = monthly_cost(
        listing_price=18000,
        epa_combined_mpg=32.0,
        vehicle_year=2019,
        vehicle_class="Sedan/Saloon",
        make="Honda",
        model="Civic",
        user_monthly_miles=1200,
        user_age_bracket="25-34",
    )
    assert result.loan_payment > 0
    assert result.fuel_cost > 0
    assert result.insurance_monthly > 0
    assert result.maintenance_monthly > 0
    assert result.depreciation_monthly > 0
    assert result.total == round(
        result.loan_payment + result.fuel_cost + result.insurance_monthly
        + result.maintenance_monthly + result.depreciation_monthly, 2
    )


def test_total_is_sum_of_components():
    result = monthly_cost(
        listing_price=25000,
        epa_combined_mpg=20.0,
        vehicle_year=2020,
        vehicle_class="Pickup",
        make="Ford",
        model="F-150",
        user_monthly_miles=1500,
        user_age_bracket="35-44",
    )
    component_sum = (
        result.loan_payment + result.fuel_cost + result.insurance_monthly
        + result.maintenance_monthly + result.depreciation_monthly
    )
    # Use pytest.approx to tolerate $0.01 floating point rounding differences.
    # Summing individually-rounded values can differ from rounding the total.
    assert result.total == pytest.approx(component_sum, abs=0.02)


# ---------------------------------------------------------------------------
# Loan payment — amortisation formula
# ---------------------------------------------------------------------------

def test_higher_price_means_higher_loan_payment():
    cheap = monthly_cost(15000, 30.0, 2019, "Sedan/Saloon", "Honda", "Civic")
    expensive = monthly_cost(30000, 30.0, 2019, "Sedan/Saloon", "Honda", "Civic")
    assert expensive.loan_payment > cheap.loan_payment


def test_loan_payment_reasonable_for_known_example():
    # $18,000 car at 8.5% for 60 months.
    # principal = 18000 * 0.90 = 16200
    # Expected payment ≈ $332/month (calculated independently).
    result = monthly_cost(
        listing_price=18000,
        epa_combined_mpg=30.0,
        vehicle_year=2020,
        vehicle_class="Sedan/Saloon",
        make="Honda",
        model="Civic",
        annual_rate=ANNUAL_LOAN_RATE,
    )
    assert 300 <= result.loan_payment <= 370, (
        f"loan payment {result.loan_payment} outside expected range for $18k car"
    )


# ---------------------------------------------------------------------------
# Fuel cost
# ---------------------------------------------------------------------------

def test_zero_mpg_uses_fallback_not_crash():
    # epa_combined_mpg=0 would cause division by zero without the fallback.
    # The function should use 25 mpg as a neutral default.
    result = monthly_cost(
        listing_price=15000,
        epa_combined_mpg=0,
        vehicle_year=2018,
        vehicle_class="Sedan/Saloon",
        make="Toyota",
        model="Camry",
    )
    assert result.fuel_cost > 0


def test_higher_mpg_means_lower_fuel_cost():
    efficient = monthly_cost(15000, 40.0, 2019, "Sedan/Saloon", "Honda", "Civic")
    inefficient = monthly_cost(15000, 15.0, 2019, "Pickup", "Ford", "F-150")
    assert efficient.fuel_cost < inefficient.fuel_cost


def test_more_monthly_miles_means_higher_fuel_cost():
    low_mileage = monthly_cost(15000, 30.0, 2019, "Sedan/Saloon", "Honda", "Civic",
                               user_monthly_miles=800)
    high_mileage = monthly_cost(15000, 30.0, 2019, "Sedan/Saloon", "Honda", "Civic",
                                user_monthly_miles=2000)
    assert high_mileage.fuel_cost > low_mileage.fuel_cost


# ---------------------------------------------------------------------------
# Insurance — vehicle class and age bracket lookups
# ---------------------------------------------------------------------------

def test_unknown_vehicle_class_uses_default():
    # If VIN wasn't decoded, vehicle_class is None → falls back to default rate.
    result = monthly_cost(
        listing_price=15000,
        epa_combined_mpg=30.0,
        vehicle_year=2018,
        vehicle_class=None,
        make="Honda",
        model="Civic",
    )
    assert result.insurance_monthly > 0


def test_young_driver_pays_more_insurance():
    young = monthly_cost(15000, 30.0, 2019, "Sedan/Saloon", "Honda", "Civic",
                         user_age_bracket="18-24")
    older = monthly_cost(15000, 30.0, 2019, "Sedan/Saloon", "Honda", "Civic",
                         user_age_bracket="45-54")
    assert young.insurance_monthly > older.insurance_monthly


def test_unknown_age_bracket_uses_default():
    result = monthly_cost(
        listing_price=15000,
        epa_combined_mpg=30.0,
        vehicle_year=2018,
        vehicle_class="Sedan/Saloon",
        make="Honda",
        model="Civic",
        user_age_bracket=None,
    )
    assert result.insurance_monthly > 0


# ---------------------------------------------------------------------------
# Maintenance — YMM lookup
# ---------------------------------------------------------------------------

def test_unknown_ymm_uses_default_maintenance():
    # A rare vehicle not in the maintenance table falls back to the default.
    result = monthly_cost(
        listing_price=23000,
        epa_combined_mpg=18.0,
        vehicle_year=2007,
        vehicle_class="Convertible/Cabriolet",
        make="Chevrolet",
        model="Corvette",
    )
    assert result.maintenance_monthly > 0


def test_truck_has_higher_maintenance_than_sedan():
    truck = monthly_cost(25000, 18.0, 2020, "Pickup", "Ford", "F-150")
    sedan = monthly_cost(15000, 32.0, 2019, "Sedan/Saloon", "Honda", "Civic")
    assert truck.maintenance_monthly > sedan.maintenance_monthly


# ---------------------------------------------------------------------------
# Depreciation — age-based rate table
# ---------------------------------------------------------------------------

def test_new_car_depreciates_faster():
    # Year 1 rate = 20%, year 10 rate = 7%.
    from datetime import date
    current_year = date.today().year
    new_car = monthly_cost(30000, 30.0, current_year, "Sedan/Saloon", "Honda", "Civic")
    old_car = monthly_cost(30000, 30.0, current_year - 10, "Sedan/Saloon", "Honda", "Civic")
    assert new_car.depreciation_monthly > old_car.depreciation_monthly


def test_very_old_car_uses_minimum_depreciation_rate():
    # Cars older than 11 years use the 4% floor rate.
    from datetime import date
    old_year = date.today().year - 15
    result = monthly_cost(
        listing_price=12000,
        epa_combined_mpg=28.0,
        vehicle_year=old_year,
        vehicle_class="Sedan/Saloon",
        make="Honda",
        model="Civic",
    )
    expected = round((12000 * 0.04) / 12, 2)
    assert result.depreciation_monthly == expected


def test_zero_price_does_not_crash():
    # Edge case: free car (price=0). Should not crash or divide by zero.
    result = monthly_cost(
        listing_price=0,
        epa_combined_mpg=30.0,
        vehicle_year=2018,
        vehicle_class="Sedan/Saloon",
        make="Honda",
        model="Civic",
    )
    assert result.loan_payment == 0.0
    assert result.total >= 0
