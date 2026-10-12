"""Latency benchmark for the copilot tier. One copilot "turn" = call 1 (model picks a tool) +
call 2 (model reads the tool result and answers). Per call we record time to first streamed
event (token or tool call), total time and reasoning tokens. Cost is logged to llm_usage.

Run: python scripts/bench_latency.py [--runs 2] model[:effort] ...   e.g. gpt-5-nano gpt-5-nano:minimal
"""

import argparse
import asyncio
import json
import statistics
import time
from types import SimpleNamespace

import asyncpg
from openai import AsyncOpenAI

from app.config import get_settings
from app.repositories.usage_repository import UsageRepository
from app.services.copilot_agent import system_prompt
from app.services.copilot_tools import TOOLS

# USD per 1M tokens (input, output); third-party-reported for models not in Settings.
EXTRA_PRICES = {  # (gpt-5.4-nano now lives in Settings.LLM_PRICES)
    "gpt-5.4-mini": (0.75, 4.50),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-6-luna": (0.10, 0.50),
}

LISTING = SimpleNamespace(
    title="2018 Honda Civic LX", price=17500, mileage=62000, platform="craigslist", id="bench"
)
SCORES = SimpleNamespace(
    deal_score=62.0, risk_score=71.0, monthly_cost=640.0,
    score_components_json={"deal": {"score": 62}, "risk": {"score": 71}},
)  # fmt: skip
QUESTION = "Is this a good price, and what are the common problems with this car?"
TOOL_RESULT = json.dumps({"market_avg": 17900, "n_comps": 12, "listing_vs_avg_pct": -2.2})


async def timed_call(client, model, effort, messages, tools):
    kwargs = {"tools": tools} if tools else {}
    if effort:
        kwargs["reasoning_effort"] = effort
    t0 = time.perf_counter()
    stream = await client.chat.completions.create(
        model=model, messages=messages, stream=True,
        stream_options={"include_usage": True}, **kwargs,
    )  # fmt: skip
    first, text, calls, usage = None, [], {}, None
    async for ch in stream:
        if ch.usage:
            usage = ch.usage
        if not ch.choices:
            continue
        d = ch.choices[0].delta
        if (d.content or d.tool_calls) and first is None:
            first = time.perf_counter() - t0
        text.append(d.content or "")
        for tc in d.tool_calls or []:
            c = calls.setdefault(tc.index, {"id": "", "name": "", "arguments": ""})
            c["id"] = tc.id or c["id"]
            if tc.function:
                c["name"] += tc.function.name or ""
                c["arguments"] += tc.function.arguments or ""
    total = time.perf_counter() - t0
    details = usage.completion_tokens_details
    reasoning = (details.reasoning_tokens if details else 0) or 0
    return {
        "first": first or total, "total": total, "calls": [calls[i] for i in sorted(calls)],
        "text": "".join(text), "usage": usage, "reasoning": reasoning,
    }  # fmt: skip


async def one_turn(client, model, effort):
    """Full copilot turn: loop model -> canned tool results until the model answers (max 5 rounds,
    like the real agent). Canned results keep the benchmark about the model, not our tools."""
    msgs = [
        {"role": "system", "content": system_prompt(LISTING, SCORES)},
        {"role": "user", "content": QUESTION},
    ]
    specs = [t.spec() for t in TOOLS]
    done = []
    for _ in range(5):
        r = await timed_call(client, model, effort, msgs, specs)
        done.append(r)
        if not r["calls"]:
            break
        msgs.append({
            "role": "assistant", "content": r["text"] or None,
            "tool_calls": [{"id": c["id"], "type": "function",
                            "function": {"name": c["name"], "arguments": c["arguments"]}}
                           for c in r["calls"]],
        })  # fmt: skip
        msgs += [
            {"role": "tool", "tool_call_id": c["id"], "content": TOOL_RESULT} for c in r["calls"]
        ]
    return done


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("variants", nargs="+")
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--show", action="store_true", help="print tool choice + answer per run")
    args = ap.parse_args()
    s = get_settings()
    client = AsyncOpenAI(api_key=s.OPENAI_API_KEY)
    pool = await asyncpg.create_pool(dsn=s.DATABASE_URL)
    usage_repo = UsageRepository(pool)
    prices = {**s.LLM_PRICES, **EXTRA_PRICES}
    print(f"{'variant':26} {'1st tok':>9} {'turn total':>10} {'reason tok':>10} {'$/turn':>8}")
    for v in args.variants:
        model, _, effort = v.partition(":")
        firsts, totals, reas, costs = [], [], [], []
        for _ in range(args.runs):
            try:
                calls = await one_turn(client, model, effort or None)
            except Exception as e:  # unsupported effort/model: report, move on
                print(f"{v:26} ERROR {type(e).__name__}: {str(e)[:90]}")
                break
            if args.show:
                tools = [c["name"] for r in calls for c in r["calls"]]
                print(f"  [{v}] tools={tools} answer={calls[-1]['text'][:400]!r}")
            p_in, p_out = prices.get(model, s.LLM_PRICE_FALLBACK)
            cost = 0.0
            for c in calls:
                u = c["usage"]
                k = (u.prompt_tokens * p_in + u.completion_tokens * p_out) / 1e6
                cost += k
                await usage_repo.log(
                    user_id=None, endpoint="bench:latency", model=model,
                    prompt_tokens=u.prompt_tokens, completion_tokens=u.completion_tokens, cost_usd=k,
                )  # fmt: skip
            firsts.append(calls[0]["first"])
            totals.append(sum(c["total"] for c in calls))
            reas.append(sum(c["reasoning"] for c in calls))
            costs.append(cost)
        if firsts:
            print(
                f"{v:26} {statistics.median(firsts):8.1f}s {statistics.median(totals):9.1f}s "
                f"{statistics.median(reas):10.0f} {statistics.median(costs):8.4f}"
            )
    await pool.close()


asyncio.run(main())
