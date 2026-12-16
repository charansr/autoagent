import logging
import re
from collections.abc import AsyncIterator

import httpx
from langsmith.wrappers import wrap_openai
from openai import AsyncOpenAI
from pydantic import BaseModel, Field, field_validator

from app.config import Settings
from app.repositories.usage_repository import UsageRepository
from app.services.score_text import EXPLAIN_VERSION, describe_scores
from scoring.reliability import ReliabilitySignals

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# ExtractionResult — the Pydantic schema OpenAI must fill in.
#
# This is passed directly to client.beta.chat.completions.parse() as
# response_format=ExtractionResult. OpenAI converts it to a JSON schema,
# sends it to the model as a constraint, and returns a validated instance.
# If the model returns data that violates the schema, the SDK raises an
# error rather than silently passing bad data through.
#
# Every field has a description — these descriptions are included in the
# JSON schema sent to the model and act as instructions. The better your
# descriptions, the better the extraction quality.
# ---------------------------------------------------------------------------


class ExtractionResult(BaseModel):
    # VIN is 17 alphanumeric characters, no I, O, or Q (SAE J454 standard).
    # Optional because many Craigslist listings don't include a VIN.
    # The validator rejects strings that don't match the pattern so a
    # hallucinated "VIN" like "unknown" never reaches the scoring engine.
    vin: str | None = Field(
        default=None,
        description=(
            "The 17-character Vehicle Identification Number if present in the text. "
            "VINs contain only letters and digits, never I, O, or Q. "
            "Return null if no valid VIN is found — do not guess."
        ),
    )

    @field_validator("vin")
    @classmethod
    def validate_vin(cls, v):
        if v is None:
            return None
        # Strip whitespace, uppercase, then check the pattern.
        v = v.strip().upper()
        if not re.fullmatch(r"[A-HJ-NPR-Z0-9]{17}", v):
            # Return None rather than raising — a malformed VIN is treated
            # the same as no VIN. The scoring engine falls back to YMM lookup.
            return None
        return v

    # owner_count and its confidence are separate fields.
    # Confidence < 0.7 means the Risk Score excludes this sub-score and
    # redistributes its weight — the PRD scoring formula requires this.
    owner_count: int | None = Field(
        default=None,
        ge=1,
        le=5,
        description=(
            "Number of previous owners mentioned in the listing. "
            "Look for phrases like 'one owner', '2 owners', 'fleet vehicle'. "
            "Return null if not mentioned."
        ),
    )
    owner_count_confidence: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Confidence in owner_count from 0.0 to 1.0. 0.0 if owner_count is null.",
    )

    # accident_mentioned is binary — the scoring engine applies a fixed
    # penalty (accident_sub = 20) or bonus (accident_sub = 100).
    # If confidence < 0.7 the sub-score is excluded entirely.
    accident_mentioned: bool | None = Field(
        default=None,
        description=(
            "True if the listing mentions any accident history, salvage title, "
            "frame damage, or collision repair. False if the listing explicitly "
            "states clean title or no accidents. Null if unclear."
        ),
    )
    accident_confidence: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Confidence in accident_mentioned from 0.0 to 1.0.",
    )

    # YMM fallback — if the listing has no VIN, the scoring engine uses
    # year/make/model to query NHTSA and market comps instead.
    year: int | None = Field(
        default=None,
        ge=1900,
        le=2100,
        description="Model year of the vehicle as a 4-digit integer.",
    )
    make: str | None = Field(
        default=None,
        description="Manufacturer name, e.g. 'Honda', 'Toyota'. Standardise capitalisation.",
    )
    model: str | None = Field(
        default=None,
        description="Model name, e.g. 'Civic', 'Camry'. Exclude trim level.",
    )


# ---------------------------------------------------------------------------
# LLMService — the single LLM gateway: every chat and embedding call in the
# app (and the offline scripts) goes through here, and each call writes a row
# to llm_usage. That table is what the $5/day circuit breaker sums over.
#
# Stored on app.state.llm (wired in main.py lifespan), injected into routes
# via Depends(get_llm_service) in dependencies.py.
#
# wrap_openai() is LangSmith's OpenAI wrapper. It intercepts every API call
# and sends a trace to LangSmith — prompt, response, token count, latency,
# cost — without any changes to the calling code. You just use the client
# exactly as normal and traces appear automatically in smith.langchain.com.
# ---------------------------------------------------------------------------


class LLMService:
    def __init__(self, settings: Settings, usage: UsageRepository):
        self._settings = settings
        self._usage = usage
        # wrap_openai patches the AsyncOpenAI client to emit LangSmith traces.
        # Tracing only activates when LANGCHAIN_TRACING_V2=true is set in .env.
        # If the env var is absent, wrap_openai is a no-op — the client works
        # normally with no tracing overhead.
        self._client = wrap_openai(
            AsyncOpenAI(
                api_key=settings.OPENAI_API_KEY,
                timeout=httpx.Timeout(settings.LLM_TIMEOUT_S, connect=5),
                max_retries=1,  # SDK default is 2; each retry multiplies the worst-case wait
            )
        )

    async def _log_usage(self, response, model: str, endpoint: str, user_id: str | None) -> None:
        # Never fail a request that already paid for its LLM call because bookkeeping broke.
        try:
            u = response.usage
            # Embedding responses report prompt/total tokens only, no completion_tokens.
            completion = getattr(u, "completion_tokens", 0)
            await self._usage.log(
                user_id=user_id,
                endpoint=endpoint,
                model=model,
                prompt_tokens=u.prompt_tokens,
                completion_tokens=completion,
                cost_usd=self._settings.cost_usd(model, u.prompt_tokens, completion),
            )
        except Exception:
            logger.exception("failed to log llm_usage for %s", endpoint)

    async def extract_features(
        self, listing_text: str, endpoint: str = "unknown", user_id: str | None = None
    ) -> ExtractionResult:
        # The system prompt defines the LLM's role and sets the conservative
        # extraction policy: return null rather than guessing. This matters
        # because a hallucinated VIN that passes the validator would cause
        # NHTSA to return wrong data for the wrong vehicle.
        system_prompt = (
            "You are a structured data extractor for used car listings. "
            "Extract only information that is explicitly stated in the text. "
            "Do not infer, guess, or fill in information that is not present. "
            "When uncertain, return null and set confidence to 0.0."
        )

        response = await self._client.beta.chat.completions.parse(
            model=self._settings.LLM_MODEL_MINI,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": listing_text},
            ],
            # response_format tells the SDK to enforce the Pydantic schema.
            # The SDK converts ExtractionResult to a JSON schema, passes it
            # to the model as a constraint, then parses and validates the
            # response back into an ExtractionResult instance automatically.
            response_format=ExtractionResult,
        )

        # .message.parsed is the validated ExtractionResult instance.
        # If parsing failed (malformed model output), it's None — we return
        # a blank result rather than crashing so /analyze degrades gracefully.
        await self._log_usage(response, self._settings.LLM_MODEL_MINI, endpoint, user_id)
        parsed = response.choices[0].message.parsed
        return parsed if parsed is not None else ExtractionResult()

    async def generate_explanation(
        self, score_components: dict, endpoint: str = "unknown", user_id: str | None = None
    ) -> dict:
        # Unlike extract_features, this is a free-text generation task —
        # we want a natural language narrative, not a structured schema.
        # So we use a regular chat completion (not .parse()) and return
        # the text directly. The response is stored as JSON with one key
        # per score so the UI can display each section independently.
        system_prompt = (
            "You are AutoAgent, a friendly car-buying assistant explaining a used car's scores "
            "to a first-time buyer. Write plain conversational English in three short paragraphs "
            "(Deal Score, Risk Score, monthly cost), two or three sentences each. "
            "Rules: no markdown, no bullet points, no headers, no asterisks. Never mention "
            "internal names such as 'sub-score', field names or IDs. Use only the facts given; "
            "do not invent numbers. A higher Deal Score means a cheaper price; a higher Risk Score "
            "means LOWER risk, so never call a high Risk Score risky. If something was not "
            "measured or is not available, say so plainly and say so "
            "plainly (a VIN only helps recall and spec checks, never the price judgement), and never describe missing data as "
            "zero or as a bad result."
        )
        user_prompt = "Explain these results for the listing:\n\n" + describe_scores(
            score_components
        )

        response = await self._client.chat.completions.create(
            model=self._settings.LLM_MODEL_MINI,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            # No max_tokens/temperature: gpt-5 models reject both (400), and the prompt already
            # asks for 2-3 sentences per section.
        )

        await self._log_usage(response, self._settings.LLM_MODEL_MINI, endpoint, user_id)
        narrative = response.choices[0].message.content or ""
        return {"narrative": narrative, "v": EXPLAIN_VERSION}

    def _model(self, tier: str) -> str:
        return self._settings.LLM_MODEL_FULL if tier == "full" else self._settings.LLM_MODEL_MINI

    async def complete(
        self,
        system: str,
        user: str,
        *,
        tier: str = "mini",
        endpoint: str = "unknown",
        user_id: str | None = None,
    ) -> str:
        """One-shot free-text generation (seller drafts, comparison narratives)."""
        model = self._model(tier)
        response = await self._client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        await self._log_usage(response, model, endpoint, user_id)
        return response.choices[0].message.content or ""

    async def chat_stream(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        *,
        tier: str = "full",
        endpoint: str = "unknown",
        user_id: str | None = None,
        tool_choice: dict | None = None,
    ) -> AsyncIterator[dict]:
        """One model turn of the copilot. Yields {"type": "token", "text"} per delta, then one
        {"type": "message", "content", "tool_calls": [{id, name, arguments}]}. Streaming reports
        usage only on a final chunk (include_usage), so the llm_usage row is written at the end."""
        model = self._model(tier)
        kwargs = {"tools": tools} if tools else {}
        if tools and tool_choice:
            kwargs["tool_choice"] = tool_choice  # e.g. force one named tool
        stream = await self._client.chat.completions.create(
            model=model,
            messages=messages,
            stream=True,
            stream_options={"include_usage": True},
            **kwargs,
        )
        text: list[str] = []
        calls: dict[int, dict] = {}  # tool-call deltas arrive in pieces, keyed by index
        usage_chunk = None
        async for chunk in stream:
            if chunk.usage:
                usage_chunk = chunk
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta.content:
                text.append(delta.content)
                yield {"type": "token", "text": delta.content}
            for tc in delta.tool_calls or []:
                c = calls.setdefault(tc.index, {"id": "", "name": "", "arguments": ""})
                c["id"] = tc.id or c["id"]
                if tc.function:
                    c["name"] += tc.function.name or ""
                    c["arguments"] += tc.function.arguments or ""
        if usage_chunk:
            await self._log_usage(usage_chunk, model, endpoint, user_id)
        yield {
            "type": "message",
            "content": "".join(text),
            "tool_calls": [calls[i] for i in sorted(calls)],
        }

    async def embed_batch(
        self, texts: list[str], endpoint: str = "unknown", user_id: str | None = None
    ) -> list[list[float]]:
        # text-embedding-3-small produces 1536-dim vectors — same model used
        # to embed the corpus in embed_chunks.py. Using the same model is
        # mandatory: query and document vectors must live in the same space
        # for cosine similarity to be meaningful.
        model = self._settings.EMBEDDING_MODEL
        response = await self._client.embeddings.create(model=model, input=texts)
        await self._log_usage(response, model, endpoint, user_id)
        return [d.embedding for d in response.data]

    async def embed(
        self, text: str, endpoint: str = "unknown", user_id: str | None = None
    ) -> list[float]:
        return (await self.embed_batch([text], endpoint, user_id))[0]

    async def extract_reliability_signals(
        self,
        chunks: list,  # list[EmbeddingChunk] — typed as list to avoid circular import
        make: str,
        model: str,
        year: int,
        endpoint: str = "unknown",
        user_id: str | None = None,
    ) -> ReliabilitySignals | None:
        # The LLM only rates structured signals; scoring.reliability maps them to
        # a number (rule 1). Source/similarity let it weigh NHTSA vs Reddit.
        excerpts = "\n\n".join(
            f"[{i + 1}] (source: {c.source}, similarity: {c.similarity:.2f})\n{c.content}"
            for i, c in enumerate(chunks)
        )
        system_prompt = (
            "You are a vehicle reliability analyst. Given complaint and review excerpts "
            "for a specific vehicle, rate the severity of problems per component on the "
            "0-3 scale, flag safety-critical and systemic issues, and report your "
            "confidence. Rate only what the excerpts support; do not output an overall score."
        )
        user_prompt = (
            f"Assess the {year} {make} {model} from these {len(chunks)} excerpts:\n\n{excerpts}"
        )
        response = await self._client.beta.chat.completions.parse(
            model=self._settings.LLM_MODEL_MINI,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format=ReliabilitySignals,
        )
        await self._log_usage(response, self._settings.LLM_MODEL_MINI, endpoint, user_id)
        # None → sub-score excluded and its weight redistributed.
        return response.choices[0].message.parsed
