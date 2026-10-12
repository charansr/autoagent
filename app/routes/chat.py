import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.clients.nhtsa import NHTSAClient
from app.dependencies import (
    get_copilot_repo,
    get_current_user_id,
    get_embedding_repo,
    get_listing_repo,
    get_llm_service,
    get_market_comps_repo,
    get_nhtsa_client,
    get_scores_repo,
    require_chat_quota,
    require_llm_budget,
)
from app.repositories.copilot_repository import CopilotRepository
from app.repositories.embedding_repository import EmbeddingRepository
from app.repositories.listing_repository import ListingRepository
from app.repositories.market_comps_repository import MarketCompsRepository
from app.repositories.scores_repository import ScoresRepository
from app.services.copilot_agent import run_copilot
from app.services.copilot_tools import ToolContext
from app.services.llm import LLMService

logger = logging.getLogger(__name__)
router = APIRouter()
HEARTBEAT_SECONDS = 15


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: uuid.UUID | None = Field(
        default=None, description="Omit to start a new conversation; echo it back to continue one."
    )


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def with_heartbeat(events: AsyncIterator[str], interval: float) -> AsyncIterator[str]:
    """Interleave an SSE comment line whenever `interval` seconds pass with no event, so proxies
    don't drop an idle connection while a slow tool runs. A pump task feeds a queue because
    wait_for() on the generator itself would cancel it mid-flight."""
    queue: asyncio.Queue = asyncio.Queue()
    done = object()

    async def pump():
        try:
            async for item in events:
                await queue.put(item)
        finally:
            await queue.put(done)

    task = asyncio.create_task(pump())
    try:
        while True:
            try:
                item = await asyncio.wait_for(queue.get(), interval)
            except TimeoutError:
                yield ": heartbeat\n\n"
                continue
            if item is done:
                return
            yield item
    finally:
        task.cancel()  # client disconnected or finished


@router.post(
    "/api/v1/chat/{listing_id}",
    dependencies=[Depends(require_chat_quota), Depends(require_llm_budget)],
)
async def chat(
    listing_id: str,
    body: ChatRequest,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    listing_repo: ListingRepository = Depends(get_listing_repo),
    scores_repo: ScoresRepository = Depends(get_scores_repo),
    copilot_repo: CopilotRepository = Depends(get_copilot_repo),
    comps_repo: MarketCompsRepository = Depends(get_market_comps_repo),
    embedding_repo: EmbeddingRepository = Depends(get_embedding_repo),
    nhtsa: NHTSAClient = Depends(get_nhtsa_client),
    llm: LLMService = Depends(get_llm_service),
):
    listing = await listing_repo.get_by_id(listing_id)
    if listing is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Listing not found")
    scores = await scores_repo.get_by_listing_id(listing_id)
    if scores is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Run /api/v1/analyze first.")

    session_id = str(body.session_id or uuid.uuid4())
    history = await copilot_repo.history(user_id, session_id) if body.session_id else []
    ctx = ToolContext(
        listing=listing, scores=scores, user_id=user_id, llm=llm, nhtsa=nhtsa,
        comps_repo=comps_repo, embedding_repo=embedding_repo, listing_repo=listing_repo,
        scores_repo=scores_repo,
    )  # fmt: skip
    model = request.app.state.settings.LLM_MODEL_FULL

    async def events() -> AsyncIterator[str]:
        try:
            await copilot_repo.add_turn(
                user_id=user_id, listing_id=listing_id, session_id=session_id,
                role="user", content=body.message,
            )  # fmt: skip
            async for ev in run_copilot(llm, ctx, history, body.message):
                if ev["type"] != "final":
                    yield sse(ev["type"], {k: v for k, v in ev.items() if k != "type"})
                    continue
                turn_id = await copilot_repo.add_turn(
                    user_id=user_id, listing_id=listing_id, session_id=session_id,
                    role="assistant", content=ev["content"], tool_calls=ev["tool_calls"],
                    model=model,
                )  # fmt: skip
                yield sse("done", {"turn_id": turn_id, "session_id": session_id})
        except Exception:
            logger.exception("copilot failed")
            yield sse("error", {"message": "The copilot hit an error. Please try again."})

    return StreamingResponse(
        with_heartbeat(events(), HEARTBEAT_SECONDS),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
