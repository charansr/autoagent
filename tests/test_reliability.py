from scoring.reliability import ReliabilitySignals, reliability_subscore


def sig(**kw) -> ReliabilitySignals:
    return ReliabilitySignals(**{"confidence": 0.9, **kw})


def test_clean_is_100():
    assert reliability_subscore(sig(), complaint_count=50) == 100.0


def test_low_confidence_excluded():
    assert reliability_subscore(sig(engine=3, confidence=0.4), complaint_count=50) is None


def test_severity_lowers_score_monotonically():
    s = [reliability_subscore(sig(engine=v), 50) for v in (0, 1, 2, 3)]
    assert s == sorted(s, reverse=True) and s[0] > s[3]


def test_systemic_and_safety_penalise_more():
    base = reliability_subscore(sig(brakes=2), 50)
    assert reliability_subscore(sig(brakes=2, systemic=True), 50) < base
    assert reliability_subscore(sig(brakes=2, safety_critical=True), 50) < base


def test_other_matters_less_than_engine():
    assert reliability_subscore(sig(other=3), 50) > reliability_subscore(sig(engine=3), 50)


def test_few_complaints_dampen_penalty():
    assert reliability_subscore(sig(engine=3), 0) > reliability_subscore(sig(engine=3), 50)


def test_floor_at_zero():
    worst = sig(
        engine=3,
        transmission=3,
        electrical=3,
        brakes=3,
        steering=3,
        airbags=3,
        other=3,
        systemic=True,
        safety_critical=True,
    )
    assert reliability_subscore(worst, 500) == 0.0
