"""Turns the stored score components into plain English for the LLM (explanations and the copilot),
so the model never sees (and so never repeats) internal field names like `accident_sub`."""

# Bump when the explanation prompt changes: cached explanations with an older version are stale.
EXPLAIN_VERSION = 2


def _word(v: float) -> str:
    return "good" if v >= 75 else "fair" if v >= 50 else "poor"


def describe_scores(components: dict) -> str:
    deal = components.get("deal") or {}
    risk = components.get("risk") or {}
    cost = components.get("cost") or {}
    inputs = components.get("inputs") or {}
    lines: list[str] = []

    if deal.get("score") is None:
        n = inputs.get("comp_count", 0)
        lines.append(
            f"Deal Score: not available. AutoAgent has only {n} comparable listings for this exact "
            "year, make and model and needs at least 5, so it makes no judgement on the price."
        )
    else:
        note = (
            " Only a few comparable listings were found, so treat it as a rough guide."
            if deal.get("low_confidence")
            else ""
        )
        if inputs.get("comps_nearby_years"):
            note += (
                " Too few listings of this exact year existed, so it was compared with the same "
                "model from nearby years, with prices adjusted for age."
            )
        lines.append(
            f"Deal Score: {deal['score']} out of 100 (higher means cheaper than comparable listings).{note}"
        )
        for label, key in (
            ("price compared with nearby listings", "local_sub"),
            ("price compared with listings nationwide", "national_sub"),
            ("how long it has been listed", "dom_sub"),
            ("price for its mileage", "mileage_sub"),
        ):
            if deal.get(key) is not None:
                lines.append(f"- {label}: {_word(deal[key])}")

    if risk.get("score") is not None:
        lines.append(f"Risk Score: {risk['score']} out of 100 (higher means LOWER risk).")
        recalls = inputs.get("open_recall_count", 0)
        lines.append(f"- open recalls: {recalls} found, rated {_word(risk.get('recall_sub') or 0)}")
        if risk.get("complaint_sub") is not None:
            lines.append(
                f"- owner complaints filed with NHTSA: {inputs.get('complaint_count', 0):,} on file, "
                f"rated {_word(risk['complaint_sub'])} compared with other years of this same model "
                "(popular cars always have many complaints, so it is not compared with other models)"
            )
        else:
            lines.append(
                "- owner complaints filed with NHTSA: not measured (no baseline for this model)"
            )
        for label, key in (
            ("number of previous owners", "owner_sub"),
            ("signs of past accidents in the listing text", "accident_sub"),
            ("reliability according to owner reports", "rag_sub"),
        ):
            v = risk.get(key)
            lines.append(
                f"- {label}: " + (f"rated {_word(v)}" if v is not None else "not measured")
            )
        if not inputs.get("vin_decoded"):
            lines.append("- no VIN was found, so recall and spec checks are estimates")
    else:
        lines.append("Risk Score: not available.")

    if cost.get("total") is not None:
        parts = (
            ("loan payment", "loan_payment"), ("fuel", "fuel_cost"),
            ("insurance", "insurance_monthly"), ("maintenance", "maintenance_monthly"),
            ("depreciation", "depreciation_monthly"),
        )  # fmt: skip
        lines.append(
            f"True Monthly Cost: about ${cost['total']:,.0f} a month: "
            + ", ".join(f"{n} ${cost[k]:,.0f}" for n, k in parts if cost.get(k) is not None)
            + "."
        )
    return "\n".join(lines)
