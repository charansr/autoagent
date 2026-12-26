"""The copilot: a LangGraph ReAct loop (model -> tools -> model ...) over the gateway.

We hand-build the graph instead of using a prebuilt agent so every model call goes through
LLMService.chat_stream (usage logging and budget) and so the loop limits are explicit."""

import json
import operator
import re
from collections.abc import AsyncIterator
from typing import Annotated, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from app.services.copilot_tools import TOOLS, TOOLS_BY_NAME, ToolContext
from app.services.score_text import describe_scores

MAX_TOOL_ROUNDS = 5

SYSTEM_PROMPT = """You are AutoAgent's car-buying copilot, discussing ONE used-car listing.

Rules:
- Answer only from tool results and the scorecard below. Never use outside knowledge for facts or numbers.
- Say where a claim comes from in plain words ("according to NHTSA complaint data", "based on this listing's text", "from owner discussions"), never with tool names or parentheses like (scorecard).
- If you do not have the data, say "I don't have data on that" instead of guessing.
- Never compute or adjust Deal, Risk or Cost scores yourself; read them from the scorecard.
- Scores are 0-100. Deal Score: higher is a better price. Risk Score: higher means LOWER risk.
- Drafts are only suggestions; you never contact sellers.
- You are talking to a first-time car buyer. Write short plain conversational English: no markdown, no asterisks, no bullet symbols, no JSON, and never show internal field names, IDs or tool names. A missing or "not measured" item is unknown, never zero or bad.

Listing: {title} | ${price:,.0f} | {mileage:,} miles | {platform}
Listing id (for tools only, never show it): {listing_id}\nScorecard:\n{scorecard}"""

# Draft requests must go through seller_drafter: it computes the counter-offer and the VIN ask in
# Python. A model-written draft could invent a price. Two gates enforce it:
# (1) wants_draft() -> the first model call is forced to call the tool (tool_choice);
# (2) the tool's body is returned verbatim, so the model never gets to rewrite its numbers.
_DRAFT_RE = re.compile(
    r"\bdraft\b|\b(write|compose|send)\b.*\b(message|e-?mail|text|note|reply|offer)\b"
    r"|(?<!should i )\b(message|e-?mail|contact|text)\s+(the|this|my)\s+(seller|owner)\b",
    re.I,
)
FORCE_DRAFT = {"type": "function", "function": {"name": "seller_drafter"}}


def wants_draft(question: str) -> bool:
    return bool(_DRAFT_RE.search(question))


STOP_NOTE = (
    "Tool budget used up or a call was repeated. Do not call more tools: "
    "answer now from what you already have."
)


class AgentState(TypedDict):
    messages: Annotated[list[dict], operator.add]
    rounds: int
    seen: list[str]  # name+args of calls already made, for loop detection
    stop: bool
    tool_log: Annotated[list[dict], operator.add]
    force_draft: bool  # the user asked for a seller message
    done: bool  # a gate produced the final answer; skip the model


def system_prompt(listing, scores) -> str:
    card = describe_scores(scores.score_components_json or {})
    return SYSTEM_PROMPT.format(
        title=listing.title, price=listing.price, mileage=listing.mileage,
        platform=listing.platform, listing_id=listing.id, scorecard=card,
    )  # fmt: skip


def build_agent(llm, ctx: ToolContext):
    specs = [t.spec() for t in TOOLS]

    async def model_node(state: AgentState) -> dict:
        write = get_stream_writer()
        messages = state["messages"]
        if state["stop"]:
            messages = [*messages, {"role": "system", "content": STOP_NOTE}]
        final = None
        async for ev in llm.chat_stream(
            messages,
            None if state["stop"] else specs,
            tier="full",
            endpoint="/api/v1/chat",
            user_id=ctx.user_id,
            tool_choice=FORCE_DRAFT if state["force_draft"] and state["rounds"] == 0 else None,
        ):
            if ev["type"] == "token":
                write(ev)
            else:
                final = ev
        msg: dict = {"role": "assistant", "content": final["content"]}
        if final["tool_calls"]:
            msg["tool_calls"] = [
                {
                    "id": c["id"],
                    "type": "function",
                    "function": {"name": c["name"], "arguments": c["arguments"]},
                }
                for c in final["tool_calls"]
            ]
        return {"messages": [msg]}

    async def tools_node(state: AgentState) -> dict:
        write = get_stream_writer()
        seen = list(state["seen"])
        stop = state["rounds"] + 1 >= MAX_TOOL_ROUNDS
        out, log = [], []
        for call in state["messages"][-1]["tool_calls"]:
            name, raw = call["function"]["name"], call["function"]["arguments"]
            key = f"{name}:{raw}"
            write({"type": "tool_start", "name": name, "args": raw})
            if key in seen:  # same tool, same args twice: the model is looping
                result, stop = {"error": "duplicate call; use the earlier result"}, True
            elif name not in TOOLS_BY_NAME:
                result = {"error": f"unknown tool {name}"}
            else:
                result = await TOOLS_BY_NAME[name].run(raw, ctx)
            seen.append(key)
            write({"type": "tool_end", "name": name, "ok": "error" not in result})
            log.append({"name": name, "args": raw, "ok": "error" not in result})
            out.append(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": json.dumps(result, default=str),
                }
            )
        update = {
            "messages": out, "rounds": state["rounds"] + 1, "seen": seen, "stop": stop,
            "tool_log": log,
        }  # fmt: skip
        if state["force_draft"] and name == "seller_drafter" and "body" in result:
            write({"type": "token", "text": result["body"]})
            update["messages"] = [*out, {"role": "assistant", "content": result["body"]}]
            update["done"] = True
        return update

    def after_model(state: AgentState) -> str:
        return "tools" if state["messages"][-1].get("tool_calls") else END

    def after_tools(state: AgentState) -> str:
        return END if state["done"] else "model"

    g = StateGraph(AgentState)
    g.add_node("model", model_node)
    g.add_node("tools", tools_node)
    g.add_edge(START, "model")
    g.add_conditional_edges("model", after_model, ["tools", END])
    g.add_conditional_edges("tools", after_tools, ["model", END])
    return g.compile()


async def run_copilot(
    llm, ctx: ToolContext, history: list[dict], question: str
) -> AsyncIterator[dict]:
    """Yields token / tool_start / tool_end events, then {"type": "final", content, tool_calls}."""
    agent = build_agent(llm, ctx)
    messages = [
        {"role": "system", "content": system_prompt(ctx.listing, ctx.scores)},
        *history,
        {"role": "user", "content": question},
    ]
    state = {
        "messages": messages, "rounds": 0, "seen": [], "stop": False, "tool_log": [],
        "force_draft": wants_draft(question), "done": False,
    }  # fmt: skip
    last = state
    async for mode, payload in agent.astream(state, stream_mode=["custom", "values"]):
        if mode == "custom":
            yield payload
        else:
            last = payload
    yield {
        "type": "final",
        "content": last["messages"][-1]["content"],
        "tool_calls": last["tool_log"],
    }
