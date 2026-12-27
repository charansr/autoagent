from app.config import Settings


def make(**kw) -> Settings:
    # _env_file=None so the developer's real .env can't leak into the test.
    base = {
        "DATABASE_URL": "postgresql://u:p@h/db",
        "OPENAI_API_KEY": "sk-test",
        "SUPABASE_URL": "https://abc.supabase.co",
    }
    return Settings(_env_file=None, **{**base, **kw})


def test_jwks_url_derived_from_supabase_url():
    assert make().jwks_url == "https://abc.supabase.co/auth/v1/.well-known/jwks.json"


def test_trailing_slash_on_supabase_url_is_tolerated():
    s = make(SUPABASE_URL="https://abc.supabase.co/")
    assert s.jwks_url == "https://abc.supabase.co/auth/v1/.well-known/jwks.json"


def test_defaults():
    s = make()
    assert (s.LLM_MODEL_MINI, s.LLM_MODEL_FULL) == ("gpt-4.1-mini", "gpt-5.4-nano")
    assert s.EMBEDDING_MODEL == "text-embedding-3-small"
    assert s.DAILY_LLM_BUDGET_USD == 5.0
    assert s.SIMILARITY_THRESHOLD == 0.60


def test_env_overrides_models(monkeypatch):
    monkeypatch.setenv("LLM_MODEL_FULL", "some-bigger-model")
    assert make().LLM_MODEL_FULL == "some-bigger-model"


def test_db_pool_defaults_match_asyncpg_and_can_shrink_for_a_pooler():
    s = make()
    assert (s.DB_POOL_MIN, s.DB_POOL_MAX, s.DB_STATEMENT_CACHE_SIZE) == (10, 10, 100)
    s = make(DB_POOL_MIN=1, DB_POOL_MAX=3, DB_STATEMENT_CACHE_SIZE=0)
    assert (s.DB_POOL_MIN, s.DB_POOL_MAX, s.DB_STATEMENT_CACHE_SIZE) == (1, 3, 0)
