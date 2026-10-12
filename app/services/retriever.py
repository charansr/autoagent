from typing import Any

from langchain_core.callbacks import AsyncCallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever


class ListingRetriever(BaseRetriever):
    """LangChain face of EmbeddingRepository.search, pinned to one vehicle so the
    Phase 3 agent can use it as a tool. Embedding goes through the gateway (rule 6)."""

    # Any: pydantic would isinstance-check these, which blocks test fakes.
    repo: Any  # EmbeddingRepository
    llm: Any  # LLMService
    make: str
    model: str
    year: int
    k: int = 5
    user_id: str | None = None

    async def _aget_relevant_documents(
        self, query: str, *, run_manager: AsyncCallbackManagerForRetrieverRun
    ) -> list[Document]:
        vec = await self.llm.embed(query, endpoint="retriever", user_id=self.user_id)
        chunks = await self.repo.search(self.make, self.model, self.year, vec, limit=self.k)
        return [
            Document(
                page_content=c.content,
                metadata={"source": c.source, "similarity": c.similarity, "tags": c.tags},
            )
            for c in chunks
        ]

    def _get_relevant_documents(self, query, *, run_manager):  # async-only: DB + LLM are async
        raise NotImplementedError("use ainvoke")
