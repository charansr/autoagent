"""Layer 4: weekly digest of thumbs-down rate and grouped comments -> docs/eval-reports/.

PYTHONPATH=. python scripts/eval_report.py
"""

import asyncio
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path

import asyncpg

from app.config import get_settings

SQL = """
    SELECT f.rating, f.comment, q.content AS question
    FROM feedback f
    JOIN copilot_turns a ON a.id = f.copilot_turn_id
    LEFT JOIN LATERAL (
        SELECT content FROM copilot_turns u
        WHERE u.session_id = a.session_id AND u.role = 'user' AND u.created_at <= a.created_at
        ORDER BY u.created_at DESC LIMIT 1
    ) q ON true
    WHERE f.created_at > now() - interval '7 days'
"""


def digest(rows: list[dict], today: date) -> str:
    out = [f"# Copilot feedback, week to {today}", ""]
    if not rows:
        return "\n".join([*out, "No feedback this week."])
    down = [r for r in rows if r["rating"] < 0]
    out.append(
        f"{len(down)} of {len(rows)} rated answers were thumbs down ({len(down) / len(rows):.0%})."
    )
    comments = Counter(
        (r["comment"] or "").strip().lower() for r in down if (r["comment"] or "").strip()
    )
    if comments:
        out += ["", "## What people said", *(f"- {c} ({n})" for c, n in comments.most_common(10))]
    silent = [r["question"] for r in down if not (r["comment"] or "").strip() and r["question"]]
    if silent:
        out += [
            "",
            "## Questions behind thumbs-down with no comment",
            *(f"- {q[:200]}" for q in silent[:10]),
        ]
    return "\n".join(out)


async def main() -> None:
    pool = await asyncpg.create_pool(get_settings().DATABASE_URL, min_size=1, max_size=1)
    rows = [dict(r) for r in await pool.fetch(SQL)]
    await pool.close()
    today = datetime.now(UTC).date()
    path = Path("docs/eval-reports") / f"feedback-{today}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(digest(rows, today) + "\n")
    print(f"wrote {path}")


if __name__ == "__main__":
    asyncio.run(main())
