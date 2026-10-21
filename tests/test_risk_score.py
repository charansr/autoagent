from scoring.risk_score import risk_score

# ---------------------------------------------------------------------------
# Happy path — all sub-scores present
# ---------------------------------------------------------------------------


def test_clean_vehicle_scores_high():
    # 0 open recalls, below-average complaints, 1 owner, no accident.
    # All sub-scores present and positive → should be 80+.
    result = risk_score(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=5,
        ymm_avg_complaint_count=20,  # well below average
        owner_count=1,
        owner_count_confidence=0.9,
        accident_mentioned=False,
        accident_confidence=0.95,
    )
    assert result.score >= 80, f"clean vehicle should score high, got {result.score}"


def test_high_risk_vehicle_scores_low():
    # 3 open recalls, 3x average complaints, 3 owners, accident mentioned.
    result = risk_score(
        open_recall_count=3,
        closed_recall_count=0,
        complaint_count=60,
        ymm_avg_complaint_count=20,  # 3x average
        owner_count=3,
        owner_count_confidence=0.9,
        accident_mentioned=True,
        accident_confidence=0.95,
    )
    assert result.score <= 35, f"high risk vehicle should score low, got {result.score}"


# ---------------------------------------------------------------------------
# NHTSA recall sub-score
# ---------------------------------------------------------------------------


def test_open_recalls_penalise_score():
    # Each open recall costs 15 points. 2 open recalls = -30 from recall_sub.
    result = risk_score(
        open_recall_count=2,
        closed_recall_count=0,
        complaint_count=10,
        ymm_avg_complaint_count=10,
        owner_count=1,
        owner_count_confidence=0.9,
        accident_mentioned=False,
        accident_confidence=0.9,
    )
    assert result.recall_sub == 70.0  # 100 - (2 * 15) = 70


def test_closed_recalls_add_bonus():
    # Closed recalls add 2 pts each — owner fixed the known issues.
    result = risk_score(
        open_recall_count=0,
        closed_recall_count=3,
        complaint_count=10,
        ymm_avg_complaint_count=10,
        owner_count=1,
        owner_count_confidence=0.9,
        accident_mentioned=False,
        accident_confidence=0.9,
    )
    # The raw value would be 106 but _clip caps it at 100 before storing.
    assert result.recall_sub == 100.0
    assert result.score <= 100


def test_recall_sub_clipped_to_zero():
    # 8 open recalls = -120 pts → clipped to 0, not negative.
    result = risk_score(
        open_recall_count=8,
        closed_recall_count=0,
        complaint_count=0,
        ymm_avg_complaint_count=10,
        owner_count=1,
        owner_count_confidence=0.9,
        accident_mentioned=False,
        accident_confidence=0.9,
    )
    assert result.recall_sub == 0.0


# ---------------------------------------------------------------------------
# Accident sub-score
# ---------------------------------------------------------------------------


def test_accident_mentioned_applies_penalty():
    # accident_mentioned=True with high confidence → accident_sub=20.
    result = risk_score(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=5,
        ymm_avg_complaint_count=10,
        owner_count=1,
        owner_count_confidence=0.9,
        accident_mentioned=True,
        accident_confidence=0.9,
    )
    assert result.accident_sub == 20.0


def test_no_accident_gives_bonus():
    # accident_mentioned=False with high confidence → accident_sub=100.
    result = risk_score(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=5,
        ymm_avg_complaint_count=10,
        owner_count=1,
        owner_count_confidence=0.9,
        accident_mentioned=False,
        accident_confidence=0.9,
    )
    assert result.accident_sub == 100.0


def test_low_accident_confidence_excludes_sub_score():
    # confidence=0.5 → LLM unsure → sub-score excluded, weight redistributed.
    # We should not penalise based on an uncertain signal.
    result = risk_score(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=5,
        ymm_avg_complaint_count=10,
        owner_count=1,
        owner_count_confidence=0.9,
        accident_mentioned=True,  # would be a penalty if trusted
        accident_confidence=0.5,  # but confidence too low
    )
    assert result.accident_sub is None
    assert "accident" in result.excluded


def test_accident_none_excludes_sub_score():
    # LLM found no signal either way → excluded.
    result = risk_score(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=5,
        ymm_avg_complaint_count=10,
        owner_count=1,
        owner_count_confidence=0.9,
        accident_mentioned=None,
        accident_confidence=0.0,
    )
    assert result.accident_sub is None
    assert "accident" in result.excluded


# ---------------------------------------------------------------------------
# Owner count sub-score
# ---------------------------------------------------------------------------


def test_single_owner_scores_100():
    result = risk_score(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=5,
        ymm_avg_complaint_count=10,
        owner_count=1,
        owner_count_confidence=0.9,
        accident_mentioned=False,
        accident_confidence=0.9,
    )
    assert result.owner_sub == 100.0


def test_five_owners_scores_zero():
    # clip(100 - (5-1)*25, 0, 100) = clip(0, 0, 100) = 0
    result = risk_score(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=5,
        ymm_avg_complaint_count=10,
        owner_count=5,
        owner_count_confidence=0.9,
        accident_mentioned=False,
        accident_confidence=0.9,
    )
    assert result.owner_sub == 0.0


def test_owner_count_none_excludes_sub_score():
    # LLM didn't find owner count in the listing → excluded.
    result = risk_score(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=5,
        ymm_avg_complaint_count=10,
        owner_count=None,
        owner_count_confidence=0.0,
        accident_mentioned=False,
        accident_confidence=0.9,
    )
    assert result.owner_sub is None
    assert "owner" in result.excluded


def test_low_owner_confidence_excludes_sub_score():
    # confidence=0.6 < 0.7 threshold → excluded even though value present.
    result = risk_score(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=5,
        ymm_avg_complaint_count=10,
        owner_count=2,
        owner_count_confidence=0.6,
        accident_mentioned=False,
        accident_confidence=0.9,
    )
    assert result.owner_sub is None
    assert "owner" in result.excluded


# ---------------------------------------------------------------------------
# Weight redistribution
# ---------------------------------------------------------------------------


def test_score_still_valid_when_most_subs_excluded():
    # Only recall is guaranteed to be present.
    # If every other sub-score is excluded, recall carries 100% of the weight.
    result = risk_score(
        open_recall_count=0,
        closed_recall_count=0,
        complaint_count=0,
        ymm_avg_complaint_count=0,  # triggers complaint exclusion
        owner_count=None,  # excluded
        owner_count_confidence=0.0,
        accident_mentioned=None,  # excluded
        accident_confidence=0.0,
        rag_reliability_score=None,  # excluded
    )
    assert result.score is not None
    assert 0 <= result.score <= 100
    assert "complaint" in result.excluded
    assert "owner" in result.excluded
    assert "accident" in result.excluded
    assert "rag" in result.excluded


def test_score_bounded_0_to_100():
    # Final score must always be in [0, 100] regardless of inputs.
    result = risk_score(
        open_recall_count=99,
        closed_recall_count=0,
        complaint_count=9999,
        ymm_avg_complaint_count=1,
        owner_count=5,
        owner_count_confidence=0.9,
        accident_mentioned=True,
        accident_confidence=0.9,
    )
    assert 0 <= result.score <= 100


def test_no_complaint_baseline_excludes_the_complaint_sub_score():
    from scoring.risk_score import risk_score

    r = risk_score(
        open_recall_count=0, closed_recall_count=0, complaint_count=400, ymm_avg_complaint_count=None,
        owner_count=1, owner_count_confidence=0.9, accident_mentioned=False, accident_confidence=0.9,
    )  # fmt: skip
    assert r.complaint_sub is None and "complaint" in r.excluded
    assert r.score == 100  # weight redistributed over the clean sub-scores that remain
