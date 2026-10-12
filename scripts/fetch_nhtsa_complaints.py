"""
Fetches NHTSA complaint narratives for the top used-car YMMs and writes a
JSONL chunk file for downstream embedding and RAG ingestion.

Run:
    source .venv/bin/activate
    python scripts/fetch_nhtsa_complaints.py

Output: data/chunks_nhtsa.jsonl — one JSON chunk per line.

Why this matters in the pipeline:
  NHTSA complaints are owner-written narratives describing real failures in
  plain English. When a user asks the RAG copilot "is the 2018 Civic
  reliable?", these chunks surface concrete, sourced evidence ("3 complaints
  about transmission slipping at 80k miles") rather than generic opinions.

Why chunk complaint narratives?
  Most summaries fit in one ~240-token chunk (p90), but long ones (up to
  ~500 tokens) would get cut off by the embedding model's token limit.
  Chunking at 300 tokens with 30-token overlap keeps every narrative fully
  represented without exceeding model limits.

System design note — selective index:
  We don't scrape all of NHTSA. We scrape only the top ~28 make/model
  combos that appear frequently in used-car searches (Civic, Camry, Accord,
  etc.). Unknown YMMs fall back to NHTSA-only risk scoring (the
  rag_reliability_score sub-score returns None and its 25% weight
  redistributes to the other sub-scores). This is a deliberate trade-off:
  completeness vs. corpus size and ingestion cost.
"""

import json
import sys
import time
from pathlib import Path

import httpx
import tiktoken

OUT_PATH = Path("data/chunks_nhtsa.jsonl")
BASE_URL = "https://api.nhtsa.gov/complaints/complaintsByVehicle"

CHUNK_SIZE = 300
CHUNK_OVERLAP = 30

# ---------------------------------------------------------------------------
# The selective YMM index — 28 make/model pairs × 9 years = up to 252 API calls.
# Chosen because these are the most-listed used cars in the US market.
# F-150 omitted: NHTSA complaints API returns 0 for all F-150 years (known gap).
# ---------------------------------------------------------------------------
YMMS: list[tuple[str, str]] = [
    ("Honda", "Civic"),
    ("Honda", "Accord"),
    ("Honda", "CR-V"),
    ("Toyota", "Camry"),
    ("Toyota", "Corolla"),
    ("Toyota", "RAV4"),
    ("Ford", "Escape"),
    ("Ford", "Explorer"),
    ("Ford", "Mustang"),
    ("Chevrolet", "Equinox"),
    ("Chevrolet", "Malibu"),
    ("Chevrolet", "Silverado 1500"),
    ("Nissan", "Altima"),
    ("Nissan", "Rogue"),
    ("Nissan", "Sentra"),
    ("Hyundai", "Elantra"),
    ("Hyundai", "Sonata"),
    ("Hyundai", "Tucson"),
    ("Kia", "Optima"),
    ("Kia", "Sportage"),
    ("Kia", "Forte"),
    ("Subaru", "Outback"),
    ("Subaru", "Forester"),
    ("Mazda", "CX-5"),
    ("Jeep", "Grand Cherokee"),
    ("Jeep", "Wrangler"),
    ("Volkswagen", "Jetta"),
    ("BMW", "3 Series"),
]

# Phase 2 breadth expansion: popular models the first 28 missed. Run with `--extra`
# so it writes data/chunks_nhtsa_extra.jsonl and leaves the original file alone.
EXTRA_YMMS: list[tuple[str, str]] = [
    ("Toyota", "Highlander"),
    ("Toyota", "Tacoma"),
    ("Toyota", "Tundra"),
    ("Toyota", "4Runner"),
    ("Toyota", "Sienna"),
    ("Honda", "Pilot"),
    ("Honda", "Odyssey"),
    ("Honda", "Fit"),
    ("Mazda", "Mazda3"),
    ("Mazda", "CX-9"),
    ("Nissan", "Pathfinder"),
    ("Nissan", "Frontier"),
    ("Ford", "Fusion"),
    ("Ford", "Edge"),
    ("Ford", "Focus"),
    ("Chevrolet", "Traverse"),
    ("Chevrolet", "Cruze"),
    ("Chevrolet", "Colorado"),
    ("Ram", "1500"),
    ("Dodge", "Durango"),
    ("Subaru", "Impreza"),
    ("Volkswagen", "Tiguan"),
]

YEARS = range(2015, 2024)  # 2015–2023 inclusive


# ---------------------------------------------------------------------------
# Chunking helpers (same logic as chunk_reddit.py)
# ---------------------------------------------------------------------------


def _chunk_tokens(tokens: list[int], size: int, overlap: int) -> list[list[int]]:
    chunks = []
    start = 0
    while start < len(tokens):
        end = start + size
        chunks.append(tokens[start:end])
        if end >= len(tokens):
            break
        start = end - overlap
    return chunks


def _build_tags(components: str | None, crash: bool, fire: bool) -> list[str]:
    tags: list[str] = []
    if components:
        # NHTSA components field can be comma-separated ("POWER TRAIN:SERVICE BRAKES")
        for part in components.replace(":", ",").split(","):
            tag = part.strip()
            if tag:
                tags.append(tag)
    if crash:
        tags.append("crash")
    if fire:
        tags.append("fire")
    return tags


# ---------------------------------------------------------------------------
# Fetch
# ---------------------------------------------------------------------------


def fetch_complaints(make: str, model: str, year: int) -> list[dict]:
    params = {"make": make, "model": model, "modelYear": year}
    try:
        resp = httpx.get(BASE_URL, params=params, timeout=20)
        resp.raise_for_status()
        return resp.json().get("results", [])
    except Exception as exc:
        print(f"    WARNING: fetch failed for {make} {model} {year}: {exc}")
        return []


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def fetch_and_chunk(ymms: list[tuple[str, str]], out_path: Path) -> None:
    enc = tiktoken.get_encoding("cl100k_base")
    out_path.parent.mkdir(exist_ok=True)

    total_complaints = 0
    total_chunks = 0
    skipped_ymmy = 0

    with out_path.open("w") as fout:
        for make, model in ymms:
            print(f"\n{make} {model}")
            ymm_complaints = 0

            for year in YEARS:
                complaints = fetch_complaints(make, model, year)
                if not complaints:
                    print(f"  {year}: 0 complaints — skipping")
                    time.sleep(0.25)
                    continue

                year_chunks = 0
                for complaint in complaints:
                    summary = (complaint.get("summary") or "").strip()
                    if not summary:
                        continue

                    # Step 3: Build content string with YMM prefix.
                    # The prefix front-loads retrieval signal: a query for
                    # "Honda Civic engine stall" hits the YMM prefix first,
                    # then the narrative detail. Without the prefix, a chunk
                    # like "car stalled on the highway" has no YMM signal at all.
                    components = complaint.get("components") or ""
                    content_prefix = f"{year} {make} {model}"
                    if components:
                        content_prefix += f" — {components}"
                    content_prefix += ": "
                    full_text = content_prefix + summary

                    # Step 4: Chunk at 300 tokens.
                    tokens = enc.encode(full_text)
                    raw_chunks = _chunk_tokens(tokens, CHUNK_SIZE, CHUNK_OVERLAP)

                    tags = _build_tags(
                        components,
                        crash=complaint.get("crash", False),
                        fire=complaint.get("fire", False),
                    )

                    for i, chunk_tok in enumerate(raw_chunks):
                        record = {
                            "content": enc.decode(chunk_tok),
                            "source": "nhtsa_complaint",
                            "make": make,
                            "model": model,
                            "year_min": year,
                            "year_max": year,
                            "tags": tags,
                            "odi_number": complaint.get("odiNumber"),
                            "chunk_index": i,
                            "total_chunks": len(raw_chunks),
                        }
                        fout.write(json.dumps(record) + "\n")
                        year_chunks += 1
                        total_chunks += 1

                ymm_complaints += len(complaints)
                total_complaints += len(complaints)
                print(f"  {year}: {len(complaints)} complaints → {year_chunks} chunks")
                time.sleep(0.3)  # polite rate limit for a public government API

            if ymm_complaints == 0:
                skipped_ymmy += 1

    print("\nDone.")
    print(f"  {total_complaints} complaints → {total_chunks} chunks → {out_path}")
    if skipped_ymmy:
        print(f"  {skipped_ymmy} YMMs had no complaints in NHTSA (normal for some models)")


if __name__ == "__main__":
    if "--extra" in sys.argv:
        fetch_and_chunk(EXTRA_YMMS, Path("data/chunks_nhtsa_extra.jsonl"))
    else:
        fetch_and_chunk(YMMS, OUT_PATH)
