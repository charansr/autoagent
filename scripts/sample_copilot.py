"""Layer 3: sample recent copilot answers and judge whether each is supported by the scorecard it
was given (RAGAS faithfulness; flag < 0.80). Answers that fail go to docs/eval-reports/.
Spends a few cents on the judge. Run weekly.

    PYTHONPATH=. python scripts/sample_copilot.py [count]

Not covered: answer relevancy (flag < 0.75) needs an embedding model wired into RAGAS; and tool
results aren't stored per turn, so the scorecard is the only context available for judging.
"""

import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import asyncpg

from app.config import get_settings

FAITHFULNESS_MIN = 0.80
SQL = """
    SELECT a.id, a.content AS answer, l.title, l.price, s.score_components_json AS components,
           (SELECT content FROM copilot_turns u WHERE u.session_id = a.session_id
              AND u.role = 'user' AND u.created_at <= a.created_at
              ORDER BY u.created_at DESC LIMIT 1) AS question
    FROM copilot_turns a
    JOIN listings l ON l.id = a.listing_id
    JOIN scores s ON s.listing_id = a.listing_id
    WHERE a.role = 'assistant' AND a.created_at > now() - interval '14 days'
    ORDER BY random() LIMIT $1
"""


def scorecard_context(components: dict, price: float, title: str) -> list[str]:
    return [f"Listing: {title}, asking price {price}", json.dumps(components, sort_keys=True)]


def flag(faithfulness: float | None) -> list[str]:
    if faithfulness is None:
        return ["faithfulness could not be scored"]
    return (
        [f"faithfulness {faithfulness:.2f} < {FAITHFULNESS_MIN:.2f}"]
        if faithfulness < FAITHFULNESS_MIN
        else []
    )


async def main(count: int) -> None:
    from openai import OpenAI
    from ragas import evaluate
    from ragas.dataset_schema import EvaluationDataset, SingleTurnSample
    from ragas.llms import llm_factory
    from ragas.metrics._faithfulness import Faithfulness

    settings = get_settings()
    pool = await asyncpg.create_pool(settings.DATABASE_URL, min_size=1, max_size=1)
    rows = [dict(r) for r in await pool.fetch(SQL, count)]
    await pool.close()
    if not rows:
        return print("no copilot answers in the last 14 days")
    samples = [
        SingleTurnSample(
            user_input=r["question"] or "",
            response=r["answer"],
            retrieved_contexts=scorecard_context(
                json.loads(r["components"]) if isinstance(r["components"], str) else r["components"],
                float(r["price"]), r["title"],
            ),
        )
        for r in rows
    ]  # fmt: skip
    # gpt-4.1-nano for the judge, as in tests/test_rag_eval.py (gpt-5-nano's reasoning breaks instructor).
    judge = llm_factory("gpt-4.1-nano", client=OpenAI(api_key=settings.OPENAI_API_KEY))
    result = evaluate(
        EvaluationDataset(samples=samples), metrics=[Faithfulness(llm=judge)], show_progress=False
    )
    scores = result.to_pandas()["faithfulness"].tolist()
    flagged = [(r, flag(None if s != s else s)) for r, s in zip(rows, scores, strict=True)]
    lines = [f"# Copilot quality sample, {datetime.now(UTC).date()}", ""]
    lines.append(f"{len(rows)} answers sampled, {sum(1 for _, f in flagged if f)} flagged.")
    for r, f in flagged:
        if f:
            lines += [
                "",
                f"## Turn {r['id']}: {', '.join(f)}",
                f"Question: {r['question']}",
                f"Answer: {r['answer'][:600]}",
            ]
    path = Path("docs/eval-reports") / f"copilot-{datetime.now(UTC).date()}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    print(f"wrote {path}")


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 20))
