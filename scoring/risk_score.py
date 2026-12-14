from dataclasses import dataclass, field


@dataclass
class RiskScoreResult:
    score: int
    recall_sub: float
    complaint_sub: float | None  # None if excluded
    owner_sub: float | None  # None if excluded (low LLM confidence)
    accident_sub: float | None  # None if excluded (low LLM confidence)
    rag_sub: float | None  # None if excluded (Phase 3 — not built yet)
    excluded: list[str] = field(default_factory=list)  # names of excluded sub-scores


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def risk_score(
    # NHTSA data
    open_recall_count: int,
    closed_recall_count: int,
    complaint_count: int,
    ymm_avg_complaint_count: float | None,  # None = no baseline: complaint sub-score excluded
    # LLM extraction
    owner_count: int | None,
    owner_count_confidence: float,
    accident_mentioned: bool | None,
    accident_confidence: float,
    # RAG reliability score — None until Phase 3
    rag_reliability_score: float | None = None,
) -> RiskScoreResult:

    # -----------------------------------------------------------------------
    # Sub-score 1: NHTSA Recall Score (weight 0.20)
    #
    # open_recall_penalty = open_recall_count * 15
    # Each open recall is -15 pts. An unfixed recall is an active safety risk.
    # closed_recall_bonus = closed_recall_count * 2
    # Fixed recalls get a small bonus — the owner took care of it.
    # clipped to [0, 100] so a car with 8 open recalls doesn't go negative.
    #
    # Never excluded — NHTSA is always available (or returns 0 if no data).
    # -----------------------------------------------------------------------
    recall_sub = _clip(
        100 - (open_recall_count * 15) + (closed_recall_count * 2),
        0,
        100,
    )

    # -----------------------------------------------------------------------
    # Sub-score 2: NHTSA Complaint Score (weight 0.20)
    #
    # Normalised against the SAME model's neighbouring model years (see
    # app/services/complaints.py), not against other models.
    # Why? A Toyota Camry has hundreds of NHTSA complaints purely because
    # millions were sold; a rare car has few because few exist. Comparing a
    # car with its own siblings cancels popularity (and age) out, so the score
    # answers "is this model year unusually bad for what this model normally
    # sees?" instead of punishing popular models.
    #
    # complaint_ratio = complaint_count / max(ymm_avg, 1)
    #   ratio = 1.0 → at average → sub = 50
    #   ratio = 2.0 → 2x average → sub = 0
    #   ratio = 0.0 → no complaints → sub = 100
    #
    # Excluded if ymm_avg_complaint_count is 0 and complaint_count is also 0
    # (rare YMM with no NHTSA data at all).
    # -----------------------------------------------------------------------
    excluded = []

    if ymm_avg_complaint_count is None or (ymm_avg_complaint_count == 0 and complaint_count == 0):
        complaint_sub = None
        excluded.append("complaint")
    else:
        complaint_ratio = complaint_count / max(ymm_avg_complaint_count, 1)
        complaint_sub = _clip(100 - (complaint_ratio * 50), 0, 100)

    # -----------------------------------------------------------------------
    # Sub-score 3: Owner Count Score (weight 0.15)
    #
    # Extracted by the LLM from listing text. More owners = more hands =
    # more unknown maintenance history = higher risk.
    #
    # 1 owner: 100, 2 owners: 75, 3 owners: 50, 4 owners: 25, 5+: 0
    # Formula: clip(100 - (owner_count - 1) * 25, 0, 100)
    #
    # Excluded when:
    #   - owner_count is None (LLM didn't find it in the text)
    #   - confidence < 0.7 (LLM wasn't sure — unreliable signal)
    # The 0.7 threshold is the PRD's confidence gate. Below it we have more
    # to lose from a wrong penalty than to gain from an uncertain one.
    # -----------------------------------------------------------------------
    if owner_count is None or owner_count_confidence < 0.7:
        owner_sub = None
        excluded.append("owner")
    else:
        owner_sub = _clip(100 - ((owner_count - 1) * 25), 0, 100)

    # -----------------------------------------------------------------------
    # Sub-score 4: Accident Signal Score (weight 0.20)
    #
    # Binary from LLM extraction. The LLM read the listing description and
    # decided: did the seller mention any accident history?
    #
    # accident_mentioned=True  → sub = 20  (major penalty — known damage)
    # accident_mentioned=False → sub = 100 (explicit clean history signal)
    # confidence < 0.7         → excluded  (LLM wasn't sure, don't penalise)
    # accident_mentioned=None  → excluded  (LLM found no signal either way)
    #
    # The asymmetry matters: we penalise hard for a confirmed accident (20),
    # but reward a clean signal (100). An uncertain LLM gets no vote at all.
    # -----------------------------------------------------------------------
    if accident_mentioned is None or accident_confidence < 0.7:
        accident_sub = None
        excluded.append("accident")
    elif accident_mentioned:
        accident_sub = 20.0
    else:
        accident_sub = 100.0

    # -----------------------------------------------------------------------
    # Sub-score 5: RAG Reliability Score (weight 0.25)
    #
    # In Phase 3, this will be the average sentiment score from the top-5
    # pgvector chunks retrieved for this YMM (Reddit + NHTSA narratives).
    # Until the RAG corpus exists, it's always excluded and its weight
    # redistributes to the other sub-scores.
    # -----------------------------------------------------------------------
    if rag_reliability_score is None:
        rag_sub = None
        excluded.append("rag")
    else:
        rag_sub = _clip(rag_reliability_score, 0, 100)

    # -----------------------------------------------------------------------
    # Weight redistribution.
    #
    # Base weights sum to 1.0. When a sub-score is excluded, its weight
    # doesn't disappear — it gets redistributed proportionally to the
    # remaining included sub-scores.
    #
    # Example: if owner and rag are excluded (weights 0.15 + 0.25 = 0.40),
    # the remaining 0.60 is redistributed so the included subs still sum to 1.0.
    #
    # adjusted_weight_i = base_weight_i / sum(included base weights)
    #
    # This is standard normalisation: divide each included weight by the
    # total of included weights so they sum to 1 again.
    # -----------------------------------------------------------------------
    base_weights = {
        "recall": (0.20, recall_sub),
        "complaint": (0.20, complaint_sub),
        "owner": (0.15, owner_sub),
        "accident": (0.20, accident_sub),
        "rag": (0.25, rag_sub),
    }

    included = {
        name: (weight, sub) for name, (weight, sub) in base_weights.items() if sub is not None
    }

    total_included_weight = sum(w for w, _ in included.values())

    raw = sum((weight / total_included_weight) * sub for weight, sub in included.values())

    return RiskScoreResult(
        score=round(_clip(raw, 0, 100)),
        recall_sub=recall_sub,
        complaint_sub=complaint_sub,
        owner_sub=owner_sub,
        accident_sub=accident_sub,
        rag_sub=rag_sub,
        excluded=excluded,
    )
