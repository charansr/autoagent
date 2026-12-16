from datetime import date

from scripts.eval_report import digest
from scripts.sample_copilot import flag, scorecard_context


def row(rating, comment=None, question="Is it reliable?"):
    return {"rating": rating, "comment": comment, "question": question}


def test_digest_counts_thumbs_down_and_groups_comments():
    md = digest(
        [row(1), row(-1, "too vague"), row(-1, "Too vague "), row(-1, None, "Why so pricey?")],
        date(2026, 12, 14),
    )
    assert "3 of 4 rated answers were thumbs down (75%)" in md
    assert "too vague (2)" in md  # grouped regardless of case and spacing
    assert "Why so pricey?" in md  # questions behind thumbs-down without a comment


def test_digest_with_no_feedback_says_so():
    assert "No feedback" in digest([], date(2026, 12, 14))


def test_flags_use_the_plan_thresholds():
    assert flag(faithfulness=0.79) == ["faithfulness 0.79 < 0.80"]
    assert flag(faithfulness=0.80) == []
    assert flag(faithfulness=None) == ["faithfulness could not be scored"]


def test_the_context_is_the_scorecard_the_copilot_was_given():
    ctx = scorecard_context({"deal": {"score": 80}}, 9000, "2015 Honda Civic")
    assert any("2015 Honda Civic" in c and "9000" in c for c in ctx)
    assert any('"score": 80' in c for c in ctx)
