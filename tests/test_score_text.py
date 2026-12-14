from app.services.score_text import describe_scores

COMPONENTS = {
    "deal": {"score": None, "low_confidence": False},
    "risk": {
        "score": 67, "recall_sub": 100, "complaint_sub": 0, "owner_sub": None,
        "accident_sub": 100, "rag_sub": None, "excluded": ["owner", "rag"],
    },
    "cost": {"total": 414.47, "loan_payment": 101.56, "fuel_cost": 131.25,
             "insurance_monthly": 130.0, "maintenance_monthly": 33.0, "depreciation_monthly": 18.0},
    "inputs": {"comp_count": 0, "open_recall_count": 0, "complaint_count": 3615, "vin_decoded": False},
}  # fmt: skip


def test_missing_deal_score_is_explained_not_shown_as_zeros():
    text = describe_scores(COMPONENTS)
    assert "Deal Score: not available" in text
    assert "0 comparable listings" in text
    assert "local_sub" not in text  # no raw sub-scores when there is no score


def test_no_internal_field_names_leak():
    text = describe_scores(COMPONENTS)
    for leaked in ("_sub", "rag_", "excluded", "vin_decoded", "complaint_count", "{", "}"):
        assert leaked not in text


def test_risk_direction_and_unmeasured_parts_are_stated():
    text = describe_scores(COMPONENTS)
    assert "67 out of 100" in text and "higher means LOWER risk" in text
    assert "3,615 on file" in text
    assert "not measured" in text  # owners + owner-reported reliability
    assert "no VIN" in text


def test_scored_deal_lists_its_parts_in_words():
    c = {**COMPONENTS, "deal": {"score": 82, "low_confidence": True, "local_sub": 0.0,
         "national_sub": 90.0, "dom_sub": 50.0, "mileage_sub": 70.0}}  # fmt: skip
    text = describe_scores(c)
    assert "Deal Score: 82 out of 100" in text
    assert "only a few comparable listings" in text.lower()  # low-confidence disclosure


def test_nearby_year_comps_and_missing_complaint_baseline_are_disclosed():
    c = {**COMPONENTS, "deal": {"score": 70, "low_confidence": False}}
    c["inputs"] = {**c["inputs"], "comps_nearby_years": True}
    c["risk"] = {**c["risk"], "complaint_sub": None}
    text = describe_scores(c)
    assert "nearby years" in text and "adjusted for age" in text
    assert "complaints filed with NHTSA: not measured" in text
