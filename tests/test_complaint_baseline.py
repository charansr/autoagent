from app.services.complaints import complaint_baseline


class FakeNhtsa:
    def __init__(self, counts):
        self.counts = counts
        self.asked = []

    async def get_complaint_count(self, make, model, year):
        self.asked.append(year)
        return self.counts.get(year)


async def test_baseline_is_the_mean_of_the_same_models_neighbouring_years():
    n = FakeNhtsa({2013: 400, 2014: 500, 2016: 300, 2017: 360, 2015: 99999})
    assert await complaint_baseline(n, "Toyota", "4Runner", 2015) == 390
    assert sorted(n.asked) == [2013, 2014, 2016, 2017]  # never the listing's own year


async def test_popularity_cancels_out_because_the_car_is_compared_with_itself():
    # a hugely popular model and a rare one, each typical for itself, get the same ratio
    popular = await complaint_baseline(
        FakeNhtsa({2013: 1000, 2014: 1000, 2016: 1000, 2017: 1000}), "A", "B", 2015
    )
    rare = await complaint_baseline(
        FakeNhtsa({2013: 10, 2014: 10, 2016: 10, 2017: 10}), "C", "D", 2015
    )
    assert 1000 / popular == 10 / rare == 1.0


async def test_failures_are_skipped_and_too_few_neighbours_means_no_baseline():
    assert await complaint_baseline(FakeNhtsa({2014: 100, 2016: 200}), "A", "B", 2015) == 150
    assert await complaint_baseline(FakeNhtsa({2014: 100}), "A", "B", 2015) is None
    assert await complaint_baseline(FakeNhtsa({}), "A", "B", 2015) is None
    assert (
        await complaint_baseline(FakeNhtsa({2014: 0, 2016: 0}), "A", "B", 2015) is None
    )  # no data, not "zero risk"
