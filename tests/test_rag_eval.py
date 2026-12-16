"""
RAGAS evaluation: context_recall as the CI gate against 20 golden questions.

System design concept — RAG as a system:
  context_recall:    does the retrieved set cover enough information to answer
                     the question? Fails when the corpus is thin, the similarity
                     threshold is too strict, or a YMM has no coverage.
  context_precision: are the highest-relevance chunks ranked first? Less useful
                     as a gate here because cosine similarity already orders
                     results best-first — precision is high by construction.

The CI gate is recall, not precision. Precision would pass even if the corpus
were nearly empty; recall catches the cases that actually matter.

Run: pytest -m integration tests/test_rag_eval.py -v -s
Requires: DATABASE_URL, OPENAI_API_KEY (+ optionally LANGCHAIN_TRACING_V2=true)
"""

import asyncio
import json
from datetime import UTC
from pathlib import Path

import asyncpg
import httpx
import pytest
from pydantic import ValidationError

from app.config import get_settings

GOLDEN_QUESTIONS_PATH = Path(__file__).parent.parent / "eval" / "golden_rag_questions.json"
CONTEXT_RECALL_THRESHOLD = 0.70
# At least this many of the 20 questions must return retrieved contexts.
# If fewer return results, the embeddings table is probably not populated.
MIN_QUESTIONS_WITH_RESULTS = 10


# ---------------------------------------------------------------------------
# CI gate test
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_rag_recall_meets_threshold():
    """Assert context_recall >= 0.70 on the 20-question golden set."""
    try:
        get_settings()
    except ValidationError as e:
        pytest.skip(f"settings incomplete ({e.error_count()} missing) — skipping integration test")

    result = asyncio.run(_run_rag_eval())

    cp = result["context_precision"]
    cr = result["context_recall"]
    n = result["questions_with_results"]
    total = result["total_questions"]

    print(f"\nRAGAS results ({n}/{total} questions returned contexts):")
    print(f"  context_precision = {cp:.3f}  (informational)")
    print(f"  context_recall    = {cr:.3f}  (threshold: {CONTEXT_RECALL_THRESHOLD})")

    assert n >= MIN_QUESTIONS_WITH_RESULTS, (
        f"Only {n}/{total} golden questions returned retrieved contexts. "
        f"Run scripts/embed_chunks.py to populate the embeddings table first."
    )
    assert cr >= CONTEXT_RECALL_THRESHOLD, (
        f"context_recall={cr:.3f} is below the {CONTEXT_RECALL_THRESHOLD} CI gate. "
        f"The corpus is missing coverage. Check SIMILARITY_THRESHOLD or run embed_chunks.py."
    )


# ---------------------------------------------------------------------------
# Async evaluation runner
# ---------------------------------------------------------------------------


async def _run_rag_eval() -> dict:
    """
    Embeds each golden question, retrieves chunks, then runs RAGAS evaluation.

    Returns a dict with keys:
        context_precision     float  RAGAS ContextPrecision score (0-1)
        context_recall        float  RAGAS ContextRecall score (0-1)
        questions_with_results int   number of questions that got retrieved contexts
        total_questions       int    total golden questions loaded
    """
    # Import here so test collection doesn't fail if ragas isn't installed
    from ragas import evaluate
    from ragas.dataset_schema import EvaluationDataset, SingleTurnSample
    from ragas.metrics._context_precision import LLMContextPrecisionWithReference
    from ragas.metrics._context_recall import LLMContextRecall

    from app.repositories.embedding_repository import EmbeddingRepository
    from app.repositories.usage_repository import UsageRepository
    from app.services.llm import LLMService

    golden = json.loads(GOLDEN_QUESTIONS_PATH.read_text())

    settings = get_settings()
    pool = await asyncpg.create_pool(
        dsn=settings.DATABASE_URL, min_size=1, max_size=3
    )  # Supabase session pooler has few slots
    embedding_repo = EmbeddingRepository(pool, settings.SIMILARITY_THRESHOLD)
    llm_service = LLMService(settings, UsageRepository(pool))

    samples: list[SingleTurnSample] = []
    questions_with_results = 0

    for case in golden:
        # Embed the actual question, not a generic YMM query.
        # Production embeds whatever the user asks; using the same question here
        # keeps the test faithful to real retrieval behavior and dramatically
        # improves recall — "What CVT problems does the 2019 Altima have?"
        # matches POWER TRAIN chunks far better than "reliability problems issues".
        query_embedding = await llm_service.embed(case["question"], endpoint="eval:rag")

        chunks = await embedding_repo.search(
            make=case["make"],
            model=case["model"],
            year=case["year"],
            query_embedding=query_embedding,
        )

        if not chunks:
            # No corpus data for this YMM — exclude from metric so a missing
            # YMM doesn't penalise the overall score, but count it so we can
            # assert that at least MIN_QUESTIONS_WITH_RESULTS have coverage.
            continue

        questions_with_results += 1
        samples.append(
            SingleTurnSample(
                user_input=case["question"],
                retrieved_contexts=[c.content for c in chunks],
                reference=case["reference"],
            )
        )

    if not samples:
        await pool.close()
        return {
            "context_precision": 0.0,
            "context_recall": 0.0,
            "questions_with_results": 0,
            "total_questions": len(golden),
        }

    dataset = EvaluationDataset(samples=samples)

    # RAGAS uses gpt-4.1-mini to judge relevance and coverage.
    # llm_factory is the 0.4.x API for wiring a provider LLM into RAGAS metrics.
    # Each metric gets the LLM injected at construction time so RAGAS can call
    # it when judging whether a retrieved chunk is relevant (ContextPrecision)
    # or whether the reference is covered by the retrieved set (ContextRecall).
    # wrap_openai in LLMService already traces to LangSmith via LANGCHAIN_TRACING_V2;
    # passing experiment_name here creates a named eval run in LangSmith for
    # trend tracking across CI runs.
    #
    # gpt-4.1-mini (not a reasoning model) is required here: RAGAS uses instructor
    # internally which imposes a low max_tokens ceiling. a reasoning model's
    # step burns the entire budget before outputting JSON. gpt-4.1-mini has no
    # reasoning step and works correctly with instructor's structured output.
    from openai import OpenAI
    from ragas.llms import llm_factory
    from ragas.run_config import RunConfig

    # RAGAS owns its OpenAI calls (sync, in threads), so we can't route them through
    # LLMService. An httpx response hook sees every call's `usage` instead; rows are
    # flushed to llm_usage after the run so judge spend counts toward the breaker.
    judge_usage: list[tuple[int, int]] = []

    def record_usage(response: httpx.Response) -> None:
        response.read()
        usage = response.json().get("usage") if response.status_code == 200 else None
        if usage:
            judge_usage.append((usage["prompt_tokens"], usage["completion_tokens"]))

    ragas_llm = llm_factory(
        "gpt-4.1-mini",
        client=OpenAI(
            api_key=settings.OPENAI_API_KEY,
            http_client=httpx.Client(event_hooks={"response": [record_usage]}),
        ),
    )

    # max_workers=16: RAGAS fires up to 16 LLM scoring calls concurrently.
    # The test still takes 2-5 minutes — that's the floor for LLM-as-judge on
    # 20 questions. Each metric decomposes references into statements and calls
    # the LLM once per statement; ~160 LLM calls is unavoidable.
    eval_result = evaluate(
        dataset=dataset,
        metrics=[
            LLMContextPrecisionWithReference(llm=ragas_llm),
            LLMContextRecall(llm=ragas_llm),
        ],
        run_config=RunConfig(max_workers=16),
        experiment_name="autoagent-rag-eval",
        show_progress=False,
    )

    usage_repo = UsageRepository(pool)
    for prompt_tokens, completion_tokens in judge_usage:
        await usage_repo.log(
            user_id=None,
            endpoint="eval:ragas-judge",
            model="gpt-4.1-mini",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=settings.cost_usd("gpt-4.1-mini", prompt_tokens, completion_tokens),
        )
    await pool.close()

    scores = eval_result.to_pandas()
    cp = float(scores["llm_context_precision_with_reference"].mean())
    cr = float(scores["context_recall"].mean())

    _log_to_langsmith(cp, cr, questions_with_results, len(golden))

    return {
        "context_precision": cp,
        "context_recall": cr,
        "questions_with_results": questions_with_results,
        "total_questions": len(golden),
    }


def _log_to_langsmith(
    context_precision: float,
    context_recall: float,
    questions_with_results: int,
    total_questions: int,
) -> None:
    """
    Logs aggregate RAGAS scores to LangSmith as a standalone trace.
    No-ops gracefully if LangSmith tracing is not enabled.

    Why log separately from RAGAS trace?  RAGAS already traces each individual
    LLM scoring call. This log captures the *aggregate* metric values as a
    single, easy-to-query event so the trend graph in LangSmith shows one data
    point per eval run rather than one per scored chunk.
    """
    cfg = get_settings()
    if "true" not in (cfg.LANGSMITH_TRACING, cfg.LANGCHAIN_TRACING_V2):
        return
    try:
        from datetime import datetime

        from langsmith import Client

        client = Client()
        now = datetime.now(UTC)
        client.create_run(
            name="rag-eval-aggregate",
            run_type="chain",
            inputs={
                "total_questions": total_questions,
                "questions_with_results": questions_with_results,
            },
            outputs={
                "context_precision": context_precision,
                "context_recall": context_recall,
            },
            project_name=cfg.LANGSMITH_PROJECT or cfg.LANGCHAIN_PROJECT or "autoagent",
            start_time=now,
            end_time=now,
        )
    except Exception as exc:
        # Best-effort — never fail the test over it, but say so (a silent pass hid a missing key).
        print(f"  WARNING: LangSmith logging failed: {exc}")
