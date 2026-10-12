"""
Fetches posts from r/MechanicAdvice and r/whatcarshouldibuy via Arctic Shift
and writes a JSONL file for downstream RAG ingestion.

Run:
    source .venv/bin/activate
    python scripts/scrape_reddit.py

Output: data/raw_reddit.jsonl — one JSON object per line.
"""

import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

SUBREDDITS = ["MechanicAdvice", "whatcarshouldibuy"]
BASE_URL = "https://arctic-shift.photon-reddit.com/api"
OUT_PATH = Path("data/raw_reddit.jsonl")
POSTS_PER_BATCH = 100
MIN_SCORE = 2  # score=0 means net-downvoted (spam/off-topic) — skip those
MAX_BATCHES_PER_SUB = 20  # 20 × 100 = 2 000 posts scanned per subreddit

# Start 12 months back so posts have had time to accumulate votes.
# Paginates further into the past from there.
_now = datetime.now(tz=UTC)
START_BEFORE = int((_now.replace(year=_now.year - 1)).timestamp())

# Sorted longest-first so "mercedes-benz" matches before "mercedes"
COMMON_MAKES = sorted(
    {
        "acura",
        "alfa romeo",
        "audi",
        "bmw",
        "buick",
        "cadillac",
        "chevrolet",
        "chrysler",
        "dodge",
        "ford",
        "genesis",
        "gmc",
        "honda",
        "hyundai",
        "infiniti",
        "jeep",
        "kia",
        "lexus",
        "lincoln",
        "mazda",
        "mercedes-benz",
        "mercedes",
        "mitsubishi",
        "nissan",
        "pontiac",
        "ram",
        "saturn",
        "scion",
        "subaru",
        "tesla",
        "toyota",
        "volkswagen",
        "vw",
        "volvo",
    },
    key=len,
    reverse=True,
)

YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-2]\d)\b")
MAKE_RE = re.compile(
    r"\b(" + "|".join(re.escape(m) for m in COMMON_MAKES) + r")\b",
    re.IGNORECASE,
)


def extract_ymm(title: str, body: str) -> dict:
    # Title usually has "2020 Highlander" — search it first, then body
    for text in (title, body, f"{title} {body}"):
        year_m = YEAR_RE.search(text)
        make_m = MAKE_RE.search(text)
        if year_m or make_m:
            return {
                "year": int(year_m.group()) if year_m else None,
                "make": make_m.group().lower() if make_m else None,
            }
    return {"year": None, "make": None}


def get_body(post: dict) -> str:
    """Return usable text for the post, handling crossposts."""
    selftext = (post.get("selftext") or "").strip()
    if selftext and selftext not in ("[removed]", "[deleted]"):
        return selftext
    # Crosspost: real content is nested inside crosspost_parent_list
    parents = post.get("crosspost_parent_list") or []
    if parents:
        parent_text = (parents[0].get("selftext") or "").strip()
        if parent_text and parent_text not in ("[removed]", "[deleted]"):
            return parent_text
    return ""


def fetch_posts(subreddit: str, before: int | None = None) -> list[dict]:
    params: dict = {"subreddit": subreddit, "limit": POSTS_PER_BATCH}
    if before is not None:
        params["before"] = before
    resp = httpx.get(f"{BASE_URL}/posts/search", params=params, timeout=30)
    resp.raise_for_status()
    return resp.json().get("data", [])


def scrape() -> None:
    OUT_PATH.parent.mkdir(exist_ok=True)
    total = 0

    with OUT_PATH.open("w") as f:
        for sub in SUBREDDITS:
            print(f"\nScraping r/{sub}...")
            before: int | None = START_BEFORE

            for batch_num in range(MAX_BATCHES_PER_SUB):
                posts = fetch_posts(sub, before=before)
                if not posts:
                    print("  no more posts")
                    break

                written = 0
                for post in posts:
                    body = get_body(post)
                    if not body:
                        continue
                    if (post.get("score") or 0) < MIN_SCORE:
                        continue

                    ymm = extract_ymm(post.get("title", ""), body)
                    record = {
                        "post_id": post["id"],
                        "subreddit": sub,
                        "title": post.get("title", ""),
                        "body": body,
                        "score": post.get("score"),
                        "created_utc": post.get("created_utc"),
                        "url": f"https://reddit.com{post['permalink']}",
                        "make": ymm["make"],
                        "year": ymm["year"],
                    }
                    f.write(json.dumps(record) + "\n")
                    written += 1
                    total += 1

                # Paginate backwards in time: oldest post's timestamp → next `before`
                before = min(p["created_utc"] for p in posts)
                cutoff = datetime.fromtimestamp(before, tz=UTC).date()
                print(f"  batch {batch_num + 1}: {written}/{len(posts)} kept  (cutoff={cutoff})")
                time.sleep(0.5)

    print(f"\nDone. {total} posts → {OUT_PATH}")


if __name__ == "__main__":
    scrape()
