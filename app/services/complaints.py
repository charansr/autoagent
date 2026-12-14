import asyncio

NEIGHBOUR_YEARS = (-2, -1, 1, 2)
MIN_NEIGHBOURS = 2


async def complaint_baseline(nhtsa, make: str, model: str, year: int) -> float | None:
    """Typical NHTSA complaint count for this model, from its own neighbouring model years.

    Popular cars attract far more complaints simply because more of them exist, and older cars
    have had longer to collect them. Comparing a car with its own siblings (year +-1, +-2)
    cancels both effects, so a Camry is judged against Camrys, not against a rare coupe.
    None (-> the complaint sub-score is excluded) when NHTSA has too little for this model.
    """
    counts = await asyncio.gather(
        *(nhtsa.get_complaint_count(make, model, year + d) for d in NEIGHBOUR_YEARS)
    )
    usable = [c for c in counts if c]  # None = NHTSA failed; 0 = no data for that year
    return sum(usable) / len(usable) if len(usable) >= MIN_NEIGHBOURS else None
