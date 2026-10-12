from app.repositories.embedding_repository import EmbeddingChunk
from app.services.retriever import ListingRetriever


class FakeLLM:
    async def embed(self, text, endpoint, user_id):
        return [0.0]


class FakeRepo:
    async def search(self, make, model, year, vec, limit):
        assert (make, model, year, limit) == ("Honda", "Civic", 2019, 5)
        return [
            EmbeddingChunk("CVT shudder", "nhtsa", make, model, 2019, 2019, ["transmission"], 0.8)
        ]


async def test_retriever_returns_documents_with_metadata():
    r = ListingRetriever(repo=FakeRepo(), llm=FakeLLM(), make="Honda", model="Civic", year=2019)
    docs = await r.ainvoke("transmission problems")
    assert docs[0].page_content == "CVT shudder"
    assert docs[0].metadata["source"] == "nhtsa" and docs[0].metadata["similarity"] == 0.8
