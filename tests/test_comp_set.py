import pytest

from app.repositories.market_comps_repository import adjust_price, build_comp_set


def row(year, price, mileage=60_000):
    return {"year": year, "price": price, "mileage_bucket": mileage}


def test_enough_exact_year_comps_are_used_as_is():
    rows = [row(2015, 10_000 + i * 100) for i in range(5)] + [row(2014, 1)]
    s = build_comp_set(rows, 2015)
    assert not s.nearby and s.exact_count == 5 and len(s.prices) == 5
    assert s.prices[0] == 10_000  # not adjusted


def test_too_few_exact_comps_widen_to_nearby_years_with_a_price_adjustment():
    rows = [
        row(2018, 20_000),
        row(2019, 21_000),
        row(2019, 21_500),
        row(2020, 23_000),
        row(2021, 24_000),
    ]
    s = build_comp_set(rows, 2019)
    assert s.nearby and s.exact_count == 2 and len(s.prices) == 5
    assert s.years_used == [2018, 2019, 2020, 2021]
    assert s.prices[0] == pytest.approx(
        adjust_price(20_000, 2018, 2019)
    )  # older comp is brought up
    assert s.prices[-1] == pytest.approx(
        adjust_price(24_000, 2021, 2019)
    )  # newer comp is brought down


def test_adjustment_is_7_percent_a_year_and_neutral_for_the_same_year():
    assert adjust_price(10_000, 2015, 2015) == 10_000
    assert adjust_price(10_000, 2014, 2015) == pytest.approx(10_700)
    assert adjust_price(10_000, 2017, 2015) == pytest.approx(10_000 / 1.07**2)


def test_comps_outside_two_years_are_ignored():
    s = build_comp_set([row(2010, 5_000)] * 6, 2015)
    assert s.prices == [] and not s.nearby


def test_no_comps_at_all():
    s = build_comp_set([], 2015)
    assert s.prices == [] and s.exact_count == 0 and not s.nearby
