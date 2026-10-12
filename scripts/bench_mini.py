"""Latency/quality benchmark for the mini tier: the four real gateway methods (extraction,
reliability signals, explanation, seller-draft completion), each with the model swapped in.
Usage: python scripts/bench_mini.py [--runs 3] model[:effort] ...   Spend goes to llm_usage."""

import argparse
import asyncio
import statistics
import time
from types import SimpleNamespace

import asyncpg

from app.config import get_settings
from app.repositories.usage_repository import UsageRepository
from app.services.llm import LLMService

LISTING = (
    "2016 Toyota Camry SE, 88,000 miles. Second owner, clean title. VIN 4T1BF1FK5GU123456. "
    "Minor fender bender in 2019, repaired at dealer, Carfax shows no structural damage. "
    "New tires, timing is fine, AC cold. $14,900 OBO."
)
COMPONENTS = {
    "deal": {"score": 71, "local_sub": 68, "national_sub": 74, "dom_sub": 80, "mileage_sub": 65},
    "risk": {"score": 64, "recall_sub": 90, "complaint_sub": 55, "owner_sub": 70, "accident_sub": 40},
    "cost": {"total": 612, "loan_payment": 290, "fuel_cost": 120, "insurance_monthly": 110,
             "maintenance_monthly": 50, "depreciation_monthly": 42},
    "inputs": {"comp_count": 14, "open_recall_count": 1, "complaint_count": 37, "vin_decoded": True},
}  # fmt: skip


async def jobs(llm, chunks):
    return {
        "extract": lambda: llm.extract_features(LISTING, "bench:mini"),
        "reliab": lambda: llm.extract_reliability_signals(
            chunks, "Toyota", "Camry", 2016, "bench:mini"
        ),
        "explain": lambda: llm.generate_explanation(COMPONENTS, "bench:mini"),
        "draft": lambda: llm.complete(
            "You write short, polite messages from a used-car buyer to a seller.",
            "Write a 3-sentence message to the seller of the 2016 Camry asking about the 2019 "
            "accident repair and for service records.", endpoint="bench:mini",
        ),
    }  # fmt: skip


def with_effort(client, effort):
    """Inject reasoning_effort into every chat call (the gateway has no such knob yet)."""
    for ns in (client.chat.completions, client.beta.chat.completions):
        for name in ("create", "parse"):
            if hasattr(ns, name):
                orig = getattr(ns, name)

                def patched(*a, _o=orig, **kw):
                    return _o(*a, reasoning_effort=effort, **kw)

                setattr(ns, name, patched)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("variants", nargs="+")
    ap.add_argument("--runs", type=int, default=3)
    args = ap.parse_args()
    s = get_settings()
    pool = await asyncpg.create_pool(dsn=s.DATABASE_URL, min_size=1, max_size=2)
    rows = await pool.fetch(
        "SELECT source, content FROM embeddings WHERE make ILIKE 'toyota' AND model ILIKE 'camry' "
        "AND source='nhtsa_complaint' LIMIT 8"
    )
    chunks = [
        SimpleNamespace(source=r["source"], similarity=0.7, content=r["content"]) for r in rows
    ]
    print(
        f"{'variant':20} " + " ".join(f"{k:>8}" for k in ("extract", "reliab", "explain", "draft"))
    )
    for v in args.variants:
        model, _, effort = v.partition(":")
        llm = LLMService(s.model_copy(update={"LLM_MODEL_MINI": model}), UsageRepository(pool))
        if effort:
            with_effort(llm._client, effort)
        times, samples = {}, {}
        try:
            for name, job in (await jobs(llm, chunks)).items():
                ts = []
                for _ in range(args.runs):
                    t0 = time.perf_counter()
                    samples[name] = await job()
                    ts.append(time.perf_counter() - t0)
                times[name] = statistics.median(ts)
        except Exception as e:
            print(f"{v:20} ERROR {type(e).__name__}: {str(e)[:100]}")
            continue
        print(f"{v:20} " + " ".join(f"{t:7.1f}s" for t in times.values()))
        ex = samples["extract"]
        print(f"   extract: vin={ex.vin} owners={ex.owner_count} accident={ex.accident_mentioned}")
        print(f"   reliab:  {samples['reliab']}")
        print(f"   draft:   {samples['draft'][:160]!r}")
    await pool.close()


asyncio.run(main())
