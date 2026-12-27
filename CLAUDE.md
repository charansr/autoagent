# Project conventions

AutoAgent is a used-car research assistant: a FastAPI backend with Celery workers, a Chrome extension and a React web app. Start with [README.md](README.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Architecture rules

1. **Scores are deterministic.** The LLM extracts structured signals; pure functions in `scoring/` compute every number.
2. **Python and TypeScript split.** LLM calls, vector search and background jobs are Python. Anything the user sees is TypeScript.
3. **Pydantic is the source of truth for data shapes.** Run `make gen-types` after changing a request or response model. Never edit generated files.
4. **SQL lives in repositories.** One class per entity on asyncpg. No ORM, and no SQL in routes or services.
5. **Alembic owns the schema.** Migrations are hand-written and never edited once applied.
6. **One LLM gateway.** In `app/`, every chat and embedding call goes through `LLMService`, which records its cost and picks the model from settings.
7. **External calls** have a timeout and degrade gracefully. Label a result "estimated" or "insufficient data" instead of failing the request.
8. **Streaming is SSE over POST**, read with `fetch` and `ReadableStream`.

## Style

- **Python:** ruff for linting and formatting, type hints, configuration through `Settings`, dependencies injected rather than global.
- **TypeScript:** strict mode, feature folders, no business logic in components.
- **Comments** explain why, not what.

## Testing

- Write a failing test before fixing a bug.
- Unit tests mock the network. Tests that need a database or a paid API are marked `integration` and excluded by default.
- Never lower a threshold or loosen a golden range to make a test pass.

| Command | Runs |
| --- | --- |
| `make check` | Lint, unit tests, generated-type check |
| `make test-db` | Repository SQL against real Postgres (`make local-up` first) |
| `make e2e`, `make e2e-web` | Browser tests |
| `make verify` | All of the above |
| `make eval` | Integration and RAGAS suites; calls paid APIs |

## Git

Work on a branch, use conventional commit messages, and keep each pull request to one change.
