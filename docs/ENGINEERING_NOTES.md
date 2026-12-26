# Engineering notes

Design decisions, measurements and known limitations.

## Decisions

| Decision | Alternative | Why, and what it costs |
| --- | --- | --- |
| Pure functions compute scores | Ask the LLM for a score | Reproducible and testable. Formulas must be tuned by hand. |
| pgvector in Postgres | A dedicated vector database | One datastore, with SQL filters next to the vectors. Less headroom at very large scale. |
| asyncpg and repositories | An ORM | Queries are explicit and easy to `EXPLAIN`. More SQL to write. |
| SSE over POST | WebSockets | The stream is one-way, so plain HTTP is enough. `EventSource` only supports GET, so the client parses the stream itself. |
| Hand-built agent graph | A prebuilt ReAct agent | Every model call is metered and every limit is visible. More code to own. |
| Force the draft tool with `tool_choice` | A prompt instruction | A prompt is a request; `tool_choice` is enforced by the API. Detecting draft requests is a heuristic. |
| Redis counter in front of Postgres | `SUM` on every request | Fast checks with a durable record. Two copies to keep in step. |
| Service worker owns the token | The content script calls the API | The listing page never shares a context with credentials. Each call takes one extra hop. |
| Generated TypeScript types | Hand-written types | One source of truth across two languages. Adds a build step. |

## Measurements

**Copilot latency.** The first model spent about 3,000 hidden reasoning tokens per turn. Benchmarking a full tool-using turn (`scripts/bench_latency.py`, median of three, canned tool results) led to a different default:

| Model | Turn time | Cost per turn |
| --- | --- | --- |
| gpt-5-nano, default effort | 19.0 s | $0.0014 |
| gpt-5-nano, minimal effort | 2.7 s | $0.0002, but it skipped its tools |
| **gpt-5.4-nano (chosen)** | **2.9 s** | **$0.0006** |
| gpt-4.1-mini | 2.2 s | $0.0009 |

The fastest and cheapest setting was wrong: it answered without looking anything up.

**The vector index is not used, and that is correct.** `EXPLAIN` shows Postgres choosing the B-tree on make and model, then ranking 50 to 400 rows exactly in about 0.5 ms. An approximate index scan that filters afterwards could miss the right rows.

**Retrieval quality.** Context recall is 0.707 and precision 0.808 on 50 questions, against a recall gate of 0.70. The original 20 questions score 0.758. Repeated runs differ by about 0.05, so the margin is within judge noise.

## Bugs worth remembering

- **Fakes hid type errors.** Postgres returns `numeric` as `Decimal`. Unit tests used floats, so two copilot tools failed only against a real database. The repository now converts at the boundary, and tool failures are logged.
- **A query only Postgres could reject.** An untyped `$3 - $4` parameter expression broke every new analysis while the unit tests passed. The repository SQL now runs against a real Postgres in CI.
- **An outage looked like a clean record.** A failed NHTSA complaint lookup counted as zero complaints. Missing and zero are now separate values.
- **Cancelled streams were free.** Usage arrives in the last chunk, so closing the tab hid the cost from the daily budget. Abandoned streams are now estimated and logged.
- **A listing was compared with itself.** After its cache expired, a re-scored car found its own old price among the comparables. It is now excluded.
- **A retired model failed quietly.** When OpenAI retired a model, RAGAS returned NaN instead of an error.

## Known limitations

**Scoring**

- NHTSA's public recall feed lists recalls by model year but not whether a given car was repaired, so recalls do not currently lower the Risk Score.
- The reliability sub-score needs owner discussions tagged with a model. The corpus does not have them yet, so its weight goes to the other sub-scores. Retrieval currently serves the copilot.
- Comparables have no location, so the local and national price terms use the same data.
- A suspiciously low price scores as a good deal, and missing data can push the Risk Score up.
- Scoring cases 21 to 50 are snapshots that catch unintended change; they are not independent answers. The 30 newer RAG questions have not been reviewed by hand.

**Data and trust**

- Listing details come from the client. The API checks the URL's host and the value ranges, but does not fetch the page to confirm them, so a signed-in user could submit a false price.
- A scorecard is cached per listing, so its monthly cost reflects the profile of whoever analysed the car first.

**Operations**

- The per-IP rate limit is held in each API process. Daily quotas are shared through Redis.
- The daily budget covers LLM calls. Scraper spend is capped per run and per user, not in total.
- A worker crash between claiming and sending an alert loses that one email.
- Apify and SMTP are tested against stand-ins, not live accounts.

## At larger scale

Scraping and LLM spend would become the constraint first, then the rate limits of the public APIs, then database connections. The next steps would be a shared cache for NHTSA and fuel lookups, a connection pooler in front of Postgres, and separate autoscaling for each queue.
