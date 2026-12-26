from dataclasses import dataclass, field

WEIGHTS = {"recall": 0.20, "complaint": 0.20, "owner": 0.15, "accident": 0.20, "rag": 0.25}
MIN_CONFIDENCE = 0.7  # an LLM signal below this gets no vote


@dataclass
class RiskScoreResult:
    score: int
    recall_sub: float
    # None = excluded
    complaint_sub: float | None
    owner_sub: float | None
    accident_sub: float | None
    rag_sub: float | None
    excluded: list[str] = field(default_factory=list)  # names of excluded sub-scores


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def risk_score(
    open_recall_count: int,
    closed_recall_count: int,
    complaint_count: int,
    ymm_avg_complaint_count: float | None,  # None = no baseline to compare with
    owner_count: int | None,
    owner_count_confidence: float,
    accident_mentioned: bool | None,
    accident_confidence: float,
    rag_reliability_score: float | None = None,
) -> RiskScoreResult:
    """How safe a purchase looks, 0-100 (higher means LOWER risk).

    A weighted average of up to five sub-scores. One with no trustworthy input is excluded, not
    guessed, and its weight is spread proportionally over the rest.
    """
    excluded = []

    # Each open recall costs 15 points; a completed one earns back 2.
    recall_sub = _clip(100 - (open_recall_count * 15) + (closed_recall_count * 2), 0, 100)

    # Judged against the same model's neighbouring years (app/services/complaints.py), so popular
    # cars are not punished for being common. At the average = 50, twice the average = 0.
    if ymm_avg_complaint_count is None or (ymm_avg_complaint_count == 0 and complaint_count == 0):
        complaint_sub = None
        excluded.append("complaint")
    else:
        complaint_ratio = complaint_count / max(ymm_avg_complaint_count, 1)
        complaint_sub = _clip(100 - (complaint_ratio * 50), 0, 100)

    # One owner = 100, minus 25 for each further owner.
    if owner_count is None or owner_count_confidence < MIN_CONFIDENCE:
        owner_sub = None
        excluded.append("owner")
    else:
        owner_sub = _clip(100 - ((owner_count - 1) * 25), 0, 100)

    if accident_mentioned is None or accident_confidence < MIN_CONFIDENCE:
        accident_sub = None
        excluded.append("accident")
    else:
        accident_sub = 20.0 if accident_mentioned else 100.0

    if rag_reliability_score is None:
        rag_sub = None
        excluded.append("rag")
    else:
        rag_sub = _clip(rag_reliability_score, 0, 100)

    subs = {
        "recall": recall_sub,
        "complaint": complaint_sub,
        "owner": owner_sub,
        "accident": accident_sub,
        "rag": rag_sub,
    }
    included = {name: sub for name, sub in subs.items() if sub is not None}
    total_weight = sum(WEIGHTS[name] for name in included)
    raw = sum((WEIGHTS[name] / total_weight) * sub for name, sub in included.items())

    return RiskScoreResult(
        score=round(_clip(raw, 0, 100)),
        recall_sub=recall_sub,
        complaint_sub=complaint_sub,
        owner_sub=owner_sub,
        accident_sub=accident_sub,
        rag_sub=rag_sub,
        excluded=excluded,
    )
