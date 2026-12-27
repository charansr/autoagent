from pydantic import BaseModel, Field


class ReliabilitySignals(BaseModel):
    """What the LLM reads out of the retrieved excerpts. It rates severity (0 none, 1 minor,
    2 moderate, 3 severe); reliability_subscore turns that into the 0-100 number."""

    engine: int = Field(default=0, ge=0, le=3)
    transmission: int = Field(default=0, ge=0, le=3)
    electrical: int = Field(default=0, ge=0, le=3)
    brakes: int = Field(default=0, ge=0, le=3)
    steering: int = Field(default=0, ge=0, le=3)
    airbags_safety: int = Field(default=0, ge=0, le=3)
    other: int = Field(default=0, ge=0, le=3)
    safety_critical: bool = Field(
        default=False, description="Any issue risks injury (fire, brake/steering loss, stall)."
    )
    systemic: bool = Field(
        default=False, description="Many owners report it, not an isolated case."
    )
    confidence: float = Field(
        ge=0.0, le=1.0, description="How well the excerpts support these ratings."
    )


# Points lost per severity level; powertrain/safety systems cost more than "other".
COMPONENT_WEIGHTS = {
    "engine": 8.0,
    "transmission": 8.0,
    "brakes": 8.0,
    "steering": 8.0,
    "airbags_safety": 8.0,
    "electrical": 5.0,
    "other": 2.5,
}
MIN_CONFIDENCE = 0.5
SYSTEMIC_MULTIPLIER = 1.25
SAFETY_CRITICAL_PENALTY = 15.0
FULL_TRUST_COMPLAINTS = 10  # at/above this many NHTSA complaints the penalty applies in full


def reliability_subscore(signals: ReliabilitySignals, complaint_count: int) -> float | None:
    """0-100 (100 = best). None = insufficient evidence, so risk_score excludes it."""
    if signals.confidence < MIN_CONFIDENCE:
        return None
    penalty = sum(w * getattr(signals, c) for c, w in COMPONENT_WEIGHTS.items())
    if signals.systemic:
        penalty *= SYSTEMIC_MULTIPLIER
    if signals.safety_critical:
        penalty += SAFETY_CRITICAL_PENALTY
    # Few official complaints → anecdotal evidence only, so trust the penalty less.
    penalty *= 0.6 + 0.4 * min(1.0, complaint_count / FULL_TRUST_COMPLAINTS)
    return max(0.0, min(100.0, 100.0 - penalty))
