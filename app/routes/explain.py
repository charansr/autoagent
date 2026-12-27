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


@router.post("/api/v1/listings/{listing_id}/explain", response_model=ExplainResponse)
async def explain_listing(
    request: Request,
    listing_id: str,
    user_id: str = Depends(get_current_user_id),
    scores_repo: ScoresRepository = Depends(get_scores_repo),
    llm: LLMService = Depends(get_llm_service),
):
    score_record = await scores_repo.get_by_listing_id(listing_id)
    if score_record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No scores found for this listing. Run /api/v1/analyze first.",
        )

    # Re-scoring clears the narrative and a prompt change bumps the version, so a match is current.
    if (score_record.explain_json or {}).get("v") == EXPLAIN_VERSION:
        return {"cached": True, "explanation": score_record.explain_json}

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

    await scores_repo.update_explain_json(listing_id, explanation)

    return {"cached": False, "explanation": explanation}
