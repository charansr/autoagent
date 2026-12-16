"""The copilot's seven tools (PRD §7.4). Each is a thin wrapper over an existing service or
repository with a Pydantic input schema. Tools return structured data and never invent numbers:
anything numeric comes from the DB, NHTSA, or a pure scoring function."""

import dataclasses
import json
import statistics
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from app.clients.fuel import EPA_MPG, EPA_MPG_DEFAULT
from app.services import listing_actions
from app.services.retriever import ListingRetriever
from scoring.cost import monthly_cost

MAX_RESULT_CHARS = 6000  # keep one noisy tool from flooding the context window


@dataclass
class ToolContext:
    """Everything a tool may touch, for one chat request. Injected, never global."""

    listing: Any  # ListingRecord
    scores: Any  # ScoreRecord
    user_id: str
    llm: Any
    nhtsa: Any
    comps_repo: Any
    embedding_repo: Any
    listing_repo: Any
    scores_repo: Any


@dataclass
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    fn: Callable[[Any, ToolContext], Awaitable[Any]]

    def spec(self) -> dict:
        """OpenAI function-calling schema, generated from the Pydantic model."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.input_model.model_json_schema(),
            },
        }

    async def run(self, raw_args: str, ctx: ToolContext) -> dict:
        """Never raises: a bad call or a failing dependency becomes {"error": ...} the model can
        read and recover from (CLAUDE.md rule 7: degrade, don't fail the request)."""
        try:
            args = self.input_model.model_validate_json(raw_args or "{}")
            result = await self.fn(args, ctx)
        except ValidationError as e:
            return {"error": f"invalid arguments: {e.errors(include_url=False)}"}
        except Exception as e:  # noqa: BLE001
            return {"error": f"{self.name} failed: {type(e).__name__}"}
        return (
            result
            if len(json.dumps(result, default=str)) <= MAX_RESULT_CHARS
            else {"error": "result too large; ask a narrower question"}
        )


class NoArgs(BaseModel):
    pass


class VinArgs(BaseModel):
    vin: str = Field(pattern=r"^[A-HJ-NPR-Z0-9]{17}$", description="17-character VIN")


class QueryArgs(BaseModel):
    query: str = Field(min_length=3, description="What to look up, e.g. 'transmission problems'")


class TextArgs(BaseModel):
    text: str = Field(
        min_length=1, max_length=10_000, description="Listing or seller text to extract facts from"
    )


class CostArgs(BaseModel):
    monthly_miles: float = Field(default=1200.0, ge=0, le=10000)
    age_bracket: str | None = Field(default=None, description="e.g. '25-34'")


class DraftArgs(BaseModel):
    goal: str = Field(
        default="",
        max_length=200,
        description="One short sentence: anything extra the buyer wants to ask",
    )


class CompareArgs(BaseModel):
    other_listing_id: str = Field(description="ID of another stored listing to compare against")


async def vin_lookup(a: VinArgs, ctx: ToolContext):
    specs = await ctx.nhtsa.decode_vin(a.vin)
    return dataclasses.asdict(specs) if specs.decoded else {"error": "VIN could not be decoded"}


async def market_pricing(_: NoArgs, ctx: ToolContext):
    l = ctx.listing  # noqa: E741
    comp_set = await ctx.comps_repo.get_comp_set(l.make, l.model, l.year)
    prices = comp_set.prices
    if not prices:
        return {"comp_count": 0, "note": "insufficient data: no comparable listings stored"}
    avg = statistics.mean(prices)
    return {
        "comp_count": len(prices),
        "average": round(avg),
        "median": round(statistics.median(prices)),
        "min": min(prices),
        "max": max(prices),
        "listing_price": l.price,
        "pct_vs_average": round((l.price - avg) / avg * 100, 1),
        "basis": (
            f"same model, nearby years {comp_set.years_used}, prices adjusted for age"
            if comp_set.nearby
            else "same model and year"
        ),
    }


async def rag_retrieval(a: QueryArgs, ctx: ToolContext):
    l = ctx.listing  # noqa: E741
    retriever = ListingRetriever(
        repo=ctx.embedding_repo, llm=ctx.llm, make=l.make, model=l.model, year=l.year,
        user_id=ctx.user_id,
    )  # fmt: skip
    docs = await retriever.ainvoke(a.query)
    if not docs:
        return {"results": [], "note": "no reliable data for this vehicle in the corpus"}
    return {
        "results": [
            {
                "source": d.metadata["source"],
                "similarity": round(d.metadata["similarity"], 2),
                "text": d.page_content[:600],
            }
            for d in docs
        ]
    }


async def listing_parser(a: TextArgs, ctx: ToolContext):
    return (
        await ctx.llm.extract_features(a.text, endpoint="copilot", user_id=ctx.user_id)
    ).model_dump()


async def cost_estimator(a: CostArgs, ctx: ToolContext):
    l = ctx.listing  # noqa: E741
    r = monthly_cost(
        listing_price=l.price,
        epa_combined_mpg=EPA_MPG.get((l.make, l.model), EPA_MPG_DEFAULT),
        vehicle_year=l.year,
        vehicle_class=None,
        make=l.make,
        model=l.model,
        user_monthly_miles=a.monthly_miles,
        user_age_bracket=a.age_bracket,
    )
    return {
        **dataclasses.asdict(r),
        "note": "estimate; vehicle class unknown so insurance is generic",
    }


async def seller_drafter(a: DraftArgs, ctx: ToolContext):
    l = ctx.listing  # noqa: E741
    comp_set = await ctx.comps_repo.get_comp_set(l.make, l.model, l.year)
    return await listing_actions.draft_seller_message(
        ctx.llm, l, ctx.scores, comp_set.prices, goal=a.goal, user_id=ctx.user_id
    )


async def comparison_tool(a: CompareArgs, ctx: ToolContext):
    other = await ctx.listing_repo.get_by_id(a.other_listing_id)
    if other is None:
        return {"error": "no stored listing with that id"}
    other_scores = await ctx.scores_repo.get_by_listing_id(other.id)
    return listing_actions.comparison_data(ctx.listing, ctx.scores, other, other_scores)


TOOLS: list[Tool] = [
    Tool("vin_lookup", "Decode a VIN with NHTSA (year, make, model, trim, engine).", VinArgs, vin_lookup),
    Tool("market_pricing", "Price statistics of comparable listings for THIS listing's vehicle, and how its price compares.", NoArgs, market_pricing),
    Tool("rag_retrieval", "Search owner complaints and reviews for THIS vehicle (reliability, common problems).", QueryArgs, rag_retrieval),
    Tool("listing_parser", "Extract VIN, owner count, accident mentions, year/make/model from pasted text.", TextArgs, listing_parser),
    Tool("cost_estimator", "Re-estimate true monthly cost for different driving miles or age bracket.", CostArgs, cost_estimator),
    Tool("seller_drafter", "Draft a message to the seller (never sent automatically).", DraftArgs, seller_drafter),
    Tool("comparison_tool", "Side-by-side scorecards of this listing and another stored listing.", CompareArgs, comparison_tool),
]  # fmt: skip
TOOLS_BY_NAME = {t.name: t for t in TOOLS}
