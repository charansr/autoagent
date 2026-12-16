"""The pure parts of proactive search: which searches to run, how a scraped item becomes a
listing, and whether a scored listing matches a preference. app/worker.py does the I/O."""

import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from urllib.parse import urlencode

from pydantic import ValidationError

from app.repositories.preferences_repository import Preference
from app.services.analysis import ListingPayload


@dataclass
class Search:
    platform: str
    make: str
    model: str
    zip_code: str
    radius_miles: int
    craigslist_site: str | None
    year_min: int | None
    year_max: int | None
    price_max: int | None
    mileage_max: int | None
    preference_ids: list[str]

    def as_dict(self) -> dict:
        return asdict(self)


def _loosest(values: list, pick):
    """One person with no limit means the shared search has no limit."""
    return None if None in values else pick(values)


def plan_searches(prefs: list[Preference]) -> list[Search]:
    """One scrape per (car, area) however many users want it: scraper runs cost money."""
    groups: dict[tuple, list[Preference]] = {}
    for p in prefs:
        if p.zip_code:
            key = (p.make.lower(), p.model.lower(), p.zip_code, p.radius_miles, p.craigslist_site)
            groups.setdefault(key, []).append(p)
    searches = []
    for group in groups.values():
        first = group[0]
        shared = dict(
            make=first.make,
            model=first.model,
            zip_code=first.zip_code,
            radius_miles=first.radius_miles,
            craigslist_site=first.craigslist_site,
            year_min=_loosest([p.year_min for p in group], min),
            year_max=_loosest([p.year_max for p in group], max),
            price_max=_loosest([p.price_max for p in group], max),
            mileage_max=_loosest([p.mileage_max for p in group], max),
            preference_ids=[p.id for p in group],
        )
        platforms = (["craigslist"] if first.craigslist_site else []) + ["cars_com"]
        searches += [Search(platform=platform, **shared) for platform in platforms]
    return searches


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def search_url(platform: str, s: Search) -> str:
    if platform == "craigslist":
        params = {
            "query": f"{s.make} {s.model}",
            "postal": s.zip_code,
            "search_distance": s.radius_miles,
            "min_auto_year": s.year_min,
            "max_auto_year": s.year_max,
            "max_price": s.price_max,
            "max_auto_miles": s.mileage_max,
            "sort": "date",
        }
        base = f"https://{s.craigslist_site}.craigslist.org/search/cta"
    else:
        params = {
            "stock_type": "used",
            "makes[]": _slug(s.make),
            "models[]": f"{_slug(s.make)}-{_slug(s.model)}",
            "zip": s.zip_code,
            "maximum_distance": s.radius_miles,
            "year_min": s.year_min,
            "year_max": s.year_max,
            "list_price_max": s.price_max,
            "mileage_max": s.mileage_max,
            "sort": "listed_at_desc",
        }
        base = "https://www.cars.com/shopping/results/"
    return f"{base}?{urlencode({k: v for k, v in params.items() if v is not None})}"


def _number(value) -> float | None:
    match = re.search(r"\d[\d,]*\.?\d*", str(value or ""))  # first number: a range is not one
    return float(match.group().replace(",", "")) if match else None


def _days_since(listed_at) -> int:
    try:
        listed = datetime.fromisoformat(str(listed_at))
    except ValueError:
        return 0
    listed = listed if listed.tzinfo else listed.replace(tzinfo=UTC)
    return max(0, (datetime.now(UTC) - listed).days)


def normalize(item: dict, s: Search) -> ListingPayload | None:
    """Scraper output is untrusted. Anything that isn't clearly the searched car, with a price
    and mileage, is dropped rather than scored on guesses."""
    title = " ".join(str(item.get("title") or "").split())  # no CR/LF: it ends up in a header
    named = f"{item.get('make', '')} {item.get('model', '')} {title}".lower()
    price, year = _number(item.get("price")), _number(item.get("year"))
    mileage, url = _number(item.get("mileage")), str(item.get("url") or "")
    # The scraper's own make/model fields win over the title; the model may carry a trim.
    stated_make = str(item.get("make") or s.make).lower()
    stated_model = str(item.get("model") or s.model).lower()
    if (
        stated_make != s.make.lower()
        or not stated_model.startswith(s.model.lower())
        or s.make.lower() not in named
        or s.model.lower() not in named
        or not price
        or year is None
        or mileage is None
        or not url.startswith("https://")
    ):
        return None
    try:
        return ListingPayload(
            url=url,
            platform=s.platform,
            title=title[:300],
            price=price,
            year=int(year),
            make=s.make,  # the preference's spelling, so comps and caches line up
            model=s.model,
            mileage=int(mileage),
            description=str(item.get("description") or title)[:8000],
            days_on_market=_days_since(item.get("listedAt")),
        )
    except ValidationError:
        return None


def matches(pref: Preference, listing: ListingPayload, scores) -> bool:
    def at_least(score, floor):  # higher is better for both scores
        return floor is None or (score is not None and score >= floor)

    return (
        (pref.year_min is None or listing.year >= pref.year_min)
        and (pref.year_max is None or listing.year <= pref.year_max)
        and (pref.price_max is None or listing.price <= pref.price_max)
        and (pref.mileage_max is None or listing.mileage <= pref.mileage_max)
        and at_least(scores.deal_score, pref.min_deal_score)
        and at_least(scores.risk_score, pref.min_risk_score)
    )
