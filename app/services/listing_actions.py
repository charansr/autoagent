"""Seller drafts and listing comparisons. Shared by the REST endpoints and the copilot tools so
both paths behave identically. Numbers are computed here in Python; the LLM only writes prose."""

import re
import statistics
from urllib.parse import quote

VIN_RE = re.compile(r"\b[A-HJ-NPR-Z0-9]{17}\b")
COUNTER_OFFER_BELOW_DEAL_SCORE = 60  # PRD §7.5


def plan_draft(listing, scores, comp_prices: list[float]) -> dict:
    """Facts the draft must contain. Deterministic: the LLM is never asked for a number."""
    market_avg = statistics.mean(comp_prices) if comp_prices else None
    counter = None
    if (
        scores is not None
        and scores.deal_score is not None
        and scores.deal_score < COUNTER_OFFER_BELOW_DEAL_SCORE
        and market_avg
        and market_avg < listing.price  # asking at or under market already: nothing to anchor to
    ):
        counter = round(market_avg / 50) * 50  # anchored to the market average, rounded to $50
    return {
        "counter_offer": counter,
        "market_avg": round(market_avg) if market_avg else None,
        "asks_for_vin": VIN_RE.search(listing.description.upper()) is None,
    }


async def draft_seller_message(llm, listing, scores, comp_prices, *, goal="", user_id=None) -> dict:
    plan = plan_draft(listing, scores, comp_prices)
    facts = [f"Listing: {listing.title}, asking ${listing.price:,.0f}, {listing.mileage:,} miles."]
    if plan["counter_offer"]:
        facts.append(
            f"Politely propose ${plan['counter_offer']:,} (similar cars average "
            f"${plan['market_avg']:,}). Use exactly this figure."
        )
    if plan["asks_for_vin"]:
        facts.append("The listing has no VIN: ask the seller for it.")
    if goal:
        facts.append(f"The buyer also wants: {goal}")
    body = await llm.complete(
        "You write short, polite, first-person messages from a used-car buyer to a seller. "
        "Under 120 words. Use only the facts given; never invent numbers. Do not mention tools or sources. "
        "No placeholders except a final '[Your name]'.",
        "\n".join(facts),
        tier="mini",
        endpoint="/api/v1/seller-draft",
        user_id=user_id,
    )
    subject = f"Question about your {listing.year} {listing.make} {listing.model}"
    is_craigslist = listing.platform == "craigslist"
    return {
        "channel": "mailto" if is_craigslist else "text",
        "subject": subject,
        "body": body,
        # Craigslist relays mail through an anonymous address we don't have, so no recipient.
        # We never send anything: the user opens the link or copies the text themselves.
        "mailto_url": f"mailto:?subject={quote(subject)}&body={quote(body)}"
        if is_craigslist
        else None,
        **plan,
    }


def comparison_data(a, sa, b, sb) -> dict:
    def side(listing, s):
        return {
            "listing_id": listing.id,
            "title": listing.title,
            "price": listing.price,
            "mileage": listing.mileage,
            "deal_score": s.deal_score if s else None,
            "risk_score": s.risk_score if s else None,
            "monthly_cost": s.monthly_cost if s else None,
            "cost_breakdown": (s.score_components_json or {}).get("cost") if s else None,
        }

    return {"a": side(a, sa), "b": side(b, sb)}


async def compare_narrative(llm, data: dict, *, user_id=None) -> str:
    return await llm.complete(
        "You compare two used cars for a buyer in 3 to 5 sentences. Higher Deal Score and higher "
        "Risk Score are both better (Risk Score 100 = lowest risk); lower monthly cost is better. Use only the "
        "numbers given, quote them, and end with a clear recommendation. If a score is "
        "null, say it is unavailable.",
        str(data),
        tier="full",
        endpoint="/api/v1/compare",
        user_id=user_id,
    )
