from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from app.dependencies import (
    get_current_user_id,
    get_llm_service,
    get_scores_repo,
    require_llm_budget,
)
from app.repositories.scores_repository import ScoresRepository
from app.services.llm import LLMService
from app.services.score_text import EXPLAIN_VERSION

router = APIRouter()


class ExplainResponse(BaseModel):
    cached: bool
    explanation: dict  # {"narrative": "<three short paragraphs>"}


@router.post(
    "/api/v1/listings/{listing_id}/explain",
    response_model=ExplainResponse,
    dependencies=[Depends(require_llm_budget)],
)
async def explain_listing(
    request: Request,
    listing_id: str,
    user_id: str = Depends(get_current_user_id),
    scores_repo: ScoresRepository = Depends(get_scores_repo),
    llm: LLMService = Depends(get_llm_service),
):
    # --- Fetch the score record ---
    # The score row must exist before we can explain it.
    # If it doesn't, the caller hasn't run /analyze yet.
    score_record = await scores_repo.get_by_listing_id(listing_id)
    if score_record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No scores found for this listing. Run /api/v1/analyze first.",
        )

    # --- Cache check ---
    # explain_json is populated the first time this endpoint is called.
    # On subsequent calls for the same listing_id we return the cached
    # narrative immediately — no LLM call, no cost.
    # This is the same DB-as-cache pattern as /analyze, but for LLM output
    # specifically. A narrative explanation never changes for a given set of
    # scores, so there's no reason to regenerate it.
    # Older explanations (prompt v1: raw field names, zeros for missing data) are regenerated.
    if (score_record.explain_json or {}).get("v") == EXPLAIN_VERSION:
        return {"cached": True, "explanation": score_record.explain_json}

    # --- Generate explanation ---
    # score_components_json holds all sub-scores from when /analyze ran.
    # We pass it directly to the LLM — no re-scoring, no re-fetching.
    if not score_record.score_components_json:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Score components missing — cannot generate explanation.",
        )

    await require_llm_budget(request)  # only the uncached path spends money
    explanation = await llm.generate_explanation(
        score_record.score_components_json,
        endpoint="/api/v1/listings/{id}/explain",
        user_id=user_id,
    )

    # --- Persist and return ---
    # Write the narrative back to the scores row so future calls are free.
    await scores_repo.update_explain_json(listing_id, explanation)

    return {"cached": False, "explanation": explanation}
