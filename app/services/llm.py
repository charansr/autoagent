import os
import re
from typing import Optional
from pydantic import BaseModel, Field, field_validator
from openai import AsyncOpenAI
from langsmith.wrappers import wrap_openai
from dotenv import load_dotenv

load_dotenv()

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
    vin: Optional[str] = Field(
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
    owner_count: Optional[int] = Field(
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
    accident_mentioned: Optional[bool] = Field(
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
    year: Optional[int] = Field(
        default=None,
        ge=1900,
        le=2100,
        description="Model year of the vehicle as a 4-digit integer.",
    )
    make: Optional[str] = Field(
        default=None,
        description="Manufacturer name, e.g. 'Honda', 'Toyota'. Standardise capitalisation.",
    )
    model: Optional[str] = Field(
        default=None,
        description="Model name, e.g. 'Civic', 'Camry'. Exclude trim level.",
    )


# ---------------------------------------------------------------------------
# LLMService — owns all LLM calls in the app.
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
    def __init__(self):
        # wrap_openai patches the AsyncOpenAI client to emit LangSmith traces.
        # Tracing only activates when LANGCHAIN_TRACING_V2=true is set in .env.
        # If the env var is absent, wrap_openai is a no-op — the client works
        # normally with no tracing overhead.
        self._client = wrap_openai(AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"]))

    async def extract_features(self, listing_text: str) -> ExtractionResult:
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
            model="gpt-5-nano",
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
        parsed = response.choices[0].message.parsed
        return parsed if parsed is not None else ExtractionResult()
