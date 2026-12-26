"""Phase 3: agent loop, tools, SSE chat, and the action endpoints. No DB, no live LLM:
the chat model is a scripted fake that returns tool calls / text in a fixed order."""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.dependencies as deps
from app.repositories.listing_repository import ListingRecord
from app.repositories.scores_repository import ScoreRecord
from app.routes.actions import router as actions_router
from app.routes.chat import router as chat_router
from app.routes.chat import with_heartbeat
from app.services.copilot_agent import MAX_TOOL_ROUNDS, run_copilot, wants_draft
from app.services.copilot_tools import TOOLS_BY_NAME, ToolContext
from app.services.counters import MemoryCounters
from app.services.listing_actions import plan_draft
from app.services.llm import LLMService
from tests.test_gateway import FakeUsage, make_settings

LISTING = ListingRecord(
    id="l1", url_hash="h", platform="craigslist", title="2018 Honda Civic", price=15000.0,
    year=2018, make="Honda", model="Civic", mileage=40000, description="runs great",
    seller_info=None, status="active", scraped_at=None,
)  # fmt: skip
SCORES = ScoreRecord(
    id="s1", listing_id="l1", deal_score=50.0, risk_score=70.0, monthly_cost=600.0,
    score_components_json={"deal": {"score": 50}},
)  # fmt: skip


def call(name, args, id="c1"):
    return {"id": id, "name": name, "arguments": json.dumps(args)}


class FakeLLM:
    """Each script entry is one model turn: (text, [tool_calls]). Records the tools offered."""

    def __init__(self, script):
        self.script = list(script)
        self.tools_offered = []
        self.tool_choices = []
        self.completions = []

    async def chat_stream(self, messages, tools=None, **kw):
        self.tools_offered.append(tools)
        self.tool_choices.append(kw.get("tool_choice"))
        text, calls = self.script.pop(0)
        for word in text.split():
            yield {"type": "token", "text": word + " "}
        yield {"type": "message", "content": text, "tool_calls": calls}

    async def complete(self, system, user, **kw):
        self.completions.append((system, user))
        return "drafted text"


class FakeComps:
    def __init__(self, prices=(12000, 14000)):
        self.prices = prices

    async def get_comp_set(self, make, model, year, **kw):
        from app.repositories.market_comps_repository import CompSet

        return CompSet(prices=[float(p) for p in self.prices], exact_count=len(self.prices))


def make_ctx(llm, comps=None):
    return ToolContext(
        listing=LISTING, scores=SCORES, user_id="u1", llm=llm, nhtsa=None,
        comps_repo=comps or FakeComps(), embedding_repo=None, listing_repo=None, scores_repo=None,
    )  # fmt: skip


async def run(llm, question="hi", ctx=None):
    return [e async for e in run_copilot(llm, ctx or make_ctx(llm), [], question)]


# --- agent loop -------------------------------------------------------------


async def test_tool_call_then_answer_streams_events_in_order():
    llm = FakeLLM([("", [call("market_pricing", {})]), ("It is priced fairly.", [])])
    events = await run(llm)
    assert [e["type"] for e in events] == [
        "tool_start",
        "tool_end",
        "token",
        "token",
        "token",
        "token",
        "final",
    ]
    assert events[1] == {"type": "tool_end", "name": "market_pricing", "ok": True}
    final = events[-1]
    assert final["content"] == "It is priced fairly."
    assert final["tool_calls"][0]["name"] == "market_pricing"


async def test_tool_result_comes_from_data_not_the_model():
    seen = []

    class Spy(FakeLLM):
        async def chat_stream(self, messages, tools=None, **kw):
            seen.append(messages)
            async for e in super().chat_stream(messages, tools, **kw):
                yield e

    await run(Spy([("", [call("market_pricing", {})]), ("ok", [])]))
    tool_msg = seen[1][-1]
    assert tool_msg["role"] == "tool"
    result = json.loads(tool_msg["content"])
    assert result["average"] == 13000 and result["pct_vs_average"] == 15.4


async def test_repeated_identical_call_stops_tool_use_and_forces_an_answer():
    same = call("market_pricing", {})
    llm = FakeLLM([("", [same]), ("", [{**same, "id": "c2"}]), ("Final answer.", [])])
    events = await run(llm)
    assert events[-1]["content"] == "Final answer."
    assert llm.tools_offered[0] is not None and llm.tools_offered[1] is not None
    assert llm.tools_offered[2] is None  # loop detected: no more tools offered


async def test_tool_rounds_are_capped():
    script = [
        ("", [call("rag_retrieval", {"query": f"question {i}"})]) for i in range(MAX_TOOL_ROUNDS)
    ]
    llm = FakeLLM([*script, ("Done.", [])])
    ctx = make_ctx(llm)
    ctx.embedding_repo = SimpleNamespace(search=_no_chunks)
    llm.embed = _embed
    events = await run(llm, ctx=ctx)
    assert sum(e["type"] == "tool_start" for e in events) == MAX_TOOL_ROUNDS
    assert llm.tools_offered[-1] is None
    assert events[-1]["content"] == "Done."


async def _no_chunks(*a, **k):
    return []


async def _embed(*a, **k):
    return [0.0]


async def test_invalid_tool_args_become_an_error_result_not_a_crash():
    llm = FakeLLM([("", [call("vin_lookup", {"vin": "bad"})]), ("Sorry.", [])])
    events = await run(llm)
    assert events[1] == {"type": "tool_end", "name": "vin_lookup", "ok": False}
    assert events[-1]["content"] == "Sorry."


async def test_unknown_tool_is_reported_to_the_model():
    llm = FakeLLM([("", [call("hack_the_planet", {})]), ("No.", [])])
    assert (await run(llm))[1]["ok"] is False


async def test_no_comps_says_insufficient_data():
    llm = FakeLLM([("", [call("market_pricing", {})]), ("ok", [])])
    events = await run(llm, ctx=make_ctx(llm, FakeComps(())))
    assert events[1]["ok"] is True  # an empty result is data, not an error


# --- seller draft planning (deterministic) ----------------------------------


def test_counter_offer_only_below_60_and_anchored_to_market_average():
    low = ScoreRecord("s", "l1", 50.0, 70.0, 600.0, None)
    assert (
        plan_draft(LISTING, low, [13000.0, 13120.0])["counter_offer"] == 13050
    )  # avg 13050 -> $50
    high = ScoreRecord("s", "l1", 75.0, 70.0, 600.0, None)
    assert plan_draft(LISTING, high, [13000.0])["counter_offer"] is None
    assert plan_draft(LISTING, low, [16000.0])["counter_offer"] is None  # already under market
    assert plan_draft(LISTING, low, [])["counter_offer"] is None


def test_asks_for_vin_only_when_listing_has_none():
    with_vin = SimpleNamespace(**{**LISTING.__dict__, "description": "VIN 1HGCM82633A004352 clean"})
    assert plan_draft(LISTING, SCORES, [])["asks_for_vin"] is True
    assert plan_draft(with_vin, SCORES, [])["asks_for_vin"] is False


# --- gateway streaming ------------------------------------------------------


def _chunk(content=None, tool=None, usage=None, choices=True):
    delta = SimpleNamespace(content=content, tool_calls=tool)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta)] if choices else [], usage=usage)


async def test_chat_stream_assembles_tool_call_deltas_and_logs_usage_once():
    def tc(index, id=None, name=None, args=None):
        return [
            SimpleNamespace(index=index, id=id, function=SimpleNamespace(name=name, arguments=args))
        ]

    async def stream():
        yield _chunk("Hi")
        yield _chunk(tool=tc(0, "c1", "vin_lookup", '{"vin":'))
        yield _chunk(tool=tc(0, None, None, '"X"}'))
        yield _chunk(usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5), choices=False)

    class Completions:
        async def create(self, **kw):
            assert kw["stream"] and kw["stream_options"] == {"include_usage": True}
            return stream()

    usage = FakeUsage()
    svc = LLMService(make_settings(), usage)
    svc._client = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    events = [e async for e in svc.chat_stream([], [{"x": 1}], endpoint="/c")]
    assert events[0] == {"type": "token", "text": "Hi"}
    assert events[-1]["tool_calls"] == [
        {"id": "c1", "name": "vin_lookup", "arguments": '{"vin":"X"}'}
    ]
    assert len(usage.logged) == 1 and usage.logged[0]["prompt_tokens"] == 10


async def test_usage_is_estimated_when_the_client_disconnects_mid_stream():
    # The usage chunk is the last one, so an abandoned stream never delivers it. The tokens were
    # still paid for and must count towards the daily budget.
    async def stream():
        yield _chunk("Hello ")
        yield _chunk("world")

    class Completions:
        async def create(self, **kw):
            return stream()

    usage = FakeUsage()
    svc = LLMService(make_settings(), usage)
    svc._client = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    events = svc.chat_stream([{"role": "user", "content": "x" * 400}], endpoint="/c")
    assert (await anext(events))["type"] == "token"
    await events.aclose()
    assert len(usage.logged) == 1
    assert usage.logged[0]["prompt_tokens"] >= 100 and usage.logged[0]["completion_tokens"] >= 1


# --- tools against the types Postgres really returns ------------------------


async def test_price_tools_work_with_the_decimal_that_postgres_returns():
    listing = replace(LISTING, price=Decimal("15000.00"))
    ctx = replace(make_ctx(FakeLLM([])), listing=listing)
    for name in ("market_pricing", "cost_estimator"):
        result = await TOOLS_BY_NAME[name].run("{}", ctx)
        assert "error" not in result, result


async def test_cost_estimator_reuses_the_scorecard_inputs():
    inputs = {"mpg": 50.0, "gas_price": 5.0, "vehicle_class": "Pickup"}
    ctx = replace(
        make_ctx(FakeLLM([])), scores=replace(SCORES, score_components_json={"inputs": inputs})
    )
    result = await TOOLS_BY_NAME["cost_estimator"].run('{"monthly_miles": 1000}', ctx)
    assert result["fuel_cost"] == 100.0  # 1000 miles / 50 mpg * $5
    assert result["insurance_monthly"] == 130.0  # the pickup rate


async def test_a_failing_tool_is_logged(caplog):
    class Boom(FakeComps):
        async def get_comp_set(self, *a, **k):
            raise RuntimeError("secret")

    result = await TOOLS_BY_NAME["market_pricing"].run("{}", make_ctx(FakeLLM([]), Boom()))
    assert "error" in result
    assert "market_pricing" in caplog.text and "secret" not in caplog.text


# --- heartbeat --------------------------------------------------------------


async def test_heartbeat_emitted_while_waiting_and_stream_not_lost():
    async def slow():
        await asyncio.sleep(0.05)
        yield "event: done\n\n"

    out = [x async for x in with_heartbeat(slow(), 0.01)]
    assert ": heartbeat\n\n" in out
    assert out[-1] == "event: done\n\n"


# --- HTTP: chat SSE + actions ----------------------------------------------


class FakeListings:
    async def get_by_id(self, i):
        return LISTING if i in ("l1", "l2") else None


class FakeScores:
    async def get_by_listing_id(self, i):
        return SCORES if i in ("l1", "l2") else None


class FakeCopilot:
    def __init__(self):
        self.turns = []
        self.hist = [{"role": "user", "content": "earlier"}]
        self.window = {}  # timedelta -> (count, oldest)

    async def user_message_window(self, user_id, window):
        return self.window.get(window, (0, None))

    async def add_turn(self, **t):
        self.turns.append(t)
        return f"turn-{len(self.turns)}"

    async def history(self, user_id, session_id, limit=10):
        return self.hist

    async def get_listing_id(self, user_id, turn_id):
        return "l1" if turn_id == "mine" else None


class FakeFeedback:
    def __init__(self):
        self.rows = []

    async def upsert(self, *a):
        self.rows.append(a)


class FakeSaved:
    def __init__(self, rows=()):
        self.rows, self.saved = list(rows), []

    async def save(self, u, lid):
        self.saved.append(lid)

    async def unsave(self, u, lid):
        self.saved.remove(lid)

    async def page(self, user_id, limit, after):
        self.after = after
        return self.rows[:limit]


def client(llm=None, copilot=None, saved=None, feedback=None):
    app = FastAPI()
    app.state.usage = FakeUsage()
    app.state.settings = make_settings()
    app.state.counters = MemoryCounters()
    app.include_router(chat_router)
    app.include_router(actions_router)
    o = app.dependency_overrides
    o[deps.get_current_user_id] = lambda: "u1"
    o[deps.get_listing_repo] = FakeListings
    o[deps.get_scores_repo] = FakeScores
    o[deps.get_market_comps_repo] = FakeComps
    o[deps.get_nhtsa_client] = lambda: None
    o[deps.get_embedding_repo] = lambda: None
    o[deps.get_llm_service] = lambda: llm or FakeLLM([])
    o[deps.get_copilot_repo] = lambda: copilot
    o[deps.get_feedback_repo] = lambda: feedback
    o[deps.get_saved_repo] = lambda: saved
    return TestClient(app)


def parse_sse(text):
    events = []
    for block in text.strip().split("\n\n"):
        if block.startswith(":"):
            continue
        name, data = block.split("\n")
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


def test_chat_streams_events_persists_both_turns_and_loads_history():
    llm = FakeLLM([("", [call("market_pricing", {})]), ("Fair price.", [])])
    cop = FakeCopilot()
    sid = "3f2b8c9e-0000-4000-8000-000000000001"
    r = client(llm, cop).post("/api/v1/chat/l1", json={"message": "good deal?", "session_id": sid})
    events = parse_sse(r.text)
    assert [n for n, _ in events if n != "token"] == ["tool_start", "tool_end", "done"]
    assert events[-1][1] == {"turn_id": "turn-2", "session_id": sid}
    assert [t["role"] for t in cop.turns] == ["user", "assistant"]
    assert cop.turns[1]["content"] == "Fair price."
    assert cop.turns[1]["tool_calls"][0]["name"] == "market_pricing"


def test_chat_error_becomes_an_error_event_not_a_500():
    class Boom(FakeLLM):
        async def chat_stream(self, *a, **k):
            raise RuntimeError("openai down")
            yield

    events = parse_sse(
        client(Boom([]), FakeCopilot()).post("/api/v1/chat/l1", json={"message": "hi"}).text
    )
    assert events == [("error", {"message": "The copilot hit an error. Please try again."})]


def test_chat_404_for_unknown_listing_and_blocked_at_budget():
    c = client(FakeLLM([]), FakeCopilot())
    assert c.post("/api/v1/chat/nope", json={"message": "hi"}).status_code == 404
    c.app.state.usage = FakeUsage([(datetime.now(UTC), 99.0)])
    assert c.post("/api/v1/chat/l1", json={"message": "hi"}).status_code == 503


def test_seller_draft_craigslist_is_mailto_with_counter_offer_and_vin_ask():
    r = client(FakeLLM([])).post("/api/v1/seller-draft/l1", json={}).json()
    assert r["channel"] == "mailto" and r["mailto_url"].startswith("mailto:?subject=")
    assert r["counter_offer"] == 13000 and r["asks_for_vin"] is True  # avg of 12k/14k, deal 50


def test_compare_returns_both_scorecards_and_narrative():
    c = client(FakeLLM([]))
    r = c.post("/api/v1/compare", json={"listing_ids": ["l1", "l2"]}).json()
    assert r["a"]["deal_score"] == 50.0 and r["narrative"] == "drafted text"
    assert c.post("/api/v1/compare", json={"listing_ids": ["l1", "nope"]}).status_code == 404
    assert c.post("/api/v1/compare", json={"listing_ids": ["l1"]}).status_code == 422


def test_feedback_only_for_own_turn():
    fb = FakeFeedback()
    c = client(copilot=FakeCopilot(), feedback=fb)
    assert (
        c.post("/api/v1/feedback", json={"copilot_turn_id": "mine", "rating": 1}).status_code == 204
    )
    assert fb.rows[0][:2] == ("u1", "l1")
    assert (
        c.post("/api/v1/feedback", json={"copilot_turn_id": "theirs", "rating": 1}).status_code
        == 404
    )
    assert (
        c.post("/api/v1/feedback", json={"copilot_turn_id": "mine", "rating": 5}).status_code == 422
    )


def test_save_and_unsave():
    saved = FakeSaved()
    c = client(saved=saved)
    assert c.put("/api/v1/listings/l1/save").status_code == 204 and saved.saved == ["l1"]
    assert c.delete("/api/v1/listings/l1/save").status_code == 204 and saved.saved == []
    assert c.put("/api/v1/listings/nope/save").status_code == 404


def test_dashboard_cursor_pagination():
    def row(i):
        return {
            "id": f"00000000-0000-0000-0000-00000000000{i}", "platform": "craigslist", "title": "t",
            "price": 1.0, "year": 2018, "make": "Honda", "model": "Civic", "mileage": 1,
            "deal_score": 1.0, "risk_score": 1.0, "monthly_cost": 1.0,
            "saved_at": datetime(2026, 1, i, tzinfo=UTC),
        }  # fmt: skip

    saved = FakeSaved([row(3), row(2), row(1)])
    c = client(saved=saved)
    page = c.get("/api/v1/dashboard/listings?limit=2").json()
    assert [i["saved_at"][:10] for i in page["items"]] == ["2026-01-03", "2026-01-02"]
    assert page["next_cursor"]
    c.get(f"/api/v1/dashboard/listings?limit=2&cursor={page['next_cursor']}")
    assert saved.after[0] == datetime(2026, 1, 2, tzinfo=UTC)  # resumes after the last item seen
    assert c.get("/api/v1/dashboard/listings?cursor=garbage").status_code == 400


def test_chat_per_user_limit_429_with_reset_at():
    cop = FakeCopilot()
    c = client(FakeLLM([("ok", [])]), cop)
    oldest = datetime.now(UTC) - timedelta(minutes=10)
    cop.window[timedelta(hours=1)] = (30, oldest)
    r = c.post("/api/v1/chat/l1", json={"message": "hi"})
    assert r.status_code == 429
    assert r.json()["detail"]["reset_at"] == (oldest + timedelta(hours=1)).isoformat()
    cop.window = {timedelta(hours=1): (29, oldest), timedelta(days=1): (150, oldest)}
    assert c.post("/api/v1/chat/l1", json={"message": "hi"}).status_code == 429  # daily cap
    cop.window = {timedelta(hours=1): (29, oldest), timedelta(days=1): (149, oldest)}
    assert c.post("/api/v1/chat/l1", json={"message": "hi"}).status_code == 200


# --- seller-draft gates -----------------------------------------------------

FORCE_DRAFT = {"type": "function", "function": {"name": "seller_drafter"}}


@pytest.mark.parametrize(
    "q",
    ["Draft a message to the seller.", "write an email to the owner", "can you message the seller?",
     "Compose an offer for me", "draft something"],
)  # fmt: skip
def test_wants_draft_true(q):
    assert wants_draft(q)


@pytest.mark.parametrize(
    "q",
    [
        "Is this a good price?",
        "What are the common problems?",
        "Does the listing text mention a previous owner?",
        "Should I contact the seller about rust?",
    ],
)
def test_wants_draft_false(q):
    assert not wants_draft(q)


async def test_draft_request_forces_the_tool_and_returns_its_body_verbatim():
    llm = FakeLLM([("I wrote my own draft instead", [call("seller_drafter", {})])])
    events = await run(llm, "Draft a message to the seller.")
    assert llm.tool_choices == [FORCE_DRAFT]  # model was not allowed to skip the tool
    assert len(llm.tool_choices) == 1  # and was not asked to rewrite the result
    final = events[-1]
    assert final["content"] == "drafted text"  # the tool's body, not the model's prose
    assert final["tool_calls"][0]["name"] == "seller_drafter"
    assert [e["text"] for e in events if e["type"] == "token"][-1] == "drafted text"


async def test_non_draft_question_is_not_forced():
    llm = FakeLLM([("Fair price.", [])])
    await run(llm, "Is this a good price?")
    assert llm.tool_choices == [None]


async def test_failed_draft_tool_falls_back_to_the_model_unforced():
    class Boom(FakeComps):
        async def get_comp_set(self, *a, **k):
            raise RuntimeError("db down")

    llm = FakeLLM([("", [call("seller_drafter", {})]), ("Sorry, I could not draft that.", [])])
    events = await run(llm, "Draft a message to the seller.", make_ctx(llm, Boom()))
    assert llm.tool_choices == [FORCE_DRAFT, None]
    assert events[-1]["content"] == "Sorry, I could not draft that."
