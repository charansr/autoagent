import pytest

from scripts.load_comps import to_row


def listing(**kw):
    return {"url": "u", "price": 9000, "year": 2014, "make": "Toyota", "model": "Camry",
            "mileage": 94_000, **kw}  # fmt: skip


def test_row_gets_a_10k_mileage_bucket():
    assert to_row(listing()) == ("Toyota", "Camry", 2014, 90_000, 9000.0)
    assert to_row(listing(mileage=96_000))[3] == 100_000


@pytest.mark.parametrize(
    "bad",
    [
        {"price": 0},
        {"price": 400_000},
        {"mileage": -1},
        {"year": 1950},
        {"make": ""},
        {"model": None},
    ],
)
def test_implausible_rows_are_dropped(bad):
    assert to_row(listing(**bad)) is None
