from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Single source of config. Everything else receives this by injection
    (FastAPI Depends / constructor args) instead of reading os.environ."""

    # extra="ignore": .env also holds LANGCHAIN_* vars that LangSmith reads itself.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str
    OPENAI_API_KEY: str
    SUPABASE_URL: str

    # Model per tier, so the provider/model is swappable via env (CLAUDE.md rule 6).
    LLM_MODEL_MINI: str = "gpt-5-nano"  # extraction, explain, drafts
    LLM_MODEL_FULL: str = "gpt-5-nano"  # copilot, comparisons
    EMBEDDING_MODEL: str = "text-embedding-3-small"  # 1536 dims; must match the corpus

    DAILY_LLM_BUDGET_USD: float = 5.0
    # Minimum cosine similarity for a retrieved chunk to count as reliable.
    SIMILARITY_THRESHOLD: float = 0.60

    @property
    def jwks_url(self) -> str:
        return f"{self.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"


@lru_cache
def get_settings() -> Settings:
    return Settings()
