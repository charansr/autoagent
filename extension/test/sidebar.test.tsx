import { render, screen, waitFor, act } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ChatEvent, WorkerRequest } from "../src/messaging";
import type { ScrapeResult } from "../src/scrapers";
import { App } from "../src/sidebar/App";
import { TransportProvider, type Transport } from "@autoagent/shared/client";
import { band } from "@autoagent/shared/scoreBand";
import { ActionBar } from "@autoagent/shared/ui/ActionBar";
import { reduce, type CopilotState } from "@autoagent/shared/useCopilot";

const listing = {
  url: "https://www.craigslist.org/view/d/x/1", platform: "craigslist" as const, title: "2013 Toyota Camry LE",
  price: 9500, year: 2013, make: "Toyota", model: "Camry", mileage: 122000, description: "d", days_on_market: 1,
};
const scrape: ScrapeResult = { ok: true, listing };

const fullListing = (over = {}) => ({
  id: "L1", platform: "craigslist", title: "t", price: 9500, year: 2013, make: "Toyota", model: "Camry",
  mileage: 122000, description: "d", status: "active",
  scores: { deal_score: 82, risk_score: 41, monthly_cost: 612.4 },
  score_components: { deal: { low_confidence: false }, risk: { excluded: [] }, inputs: { vin_decoded: true } },
  explanation: null, ...over,
});

type Handler = (m: WorkerRequest) => unknown;
function mockWorker(routes: Record<string, Handler>) {
  const sendMessage = vi.fn(async (m: WorkerRequest) => {
    if (m.type === "auth_state") return { signedIn: true, email: "a@b.c" };
    if (m.type !== "api") return undefined;
    const h = routes[`${m.method} ${m.path}`];
    if (!h) return { ok: false, status: 404, error: `unmocked ${m.method} ${m.path}` };
    return h(m);
  });
  vi.stubGlobal("chrome", { runtime: { sendMessage } });
  return sendMessage;
}
const ok = (data: unknown) => ({ ok: true, data });
const happy = (over = {}): Record<string, Handler> => ({
  "GET /api/v1/auth/me": () => ok({ email: "a@b.c", monthly_mileage_est: 900, age_bracket: "25-34" }),
  "POST /api/v1/analyze": () => ok({ cached: false, listing_id: "L1", scores: {} }),
  "GET /api/v1/listings/L1": () => ok(fullListing(over)),
  "GET /api/v1/quota": () => ok({ analyze_limit: 10, analyze_remaining: 7 }),
});

beforeEach(() => vi.unstubAllGlobals());
afterEach(() => vi.unstubAllGlobals());

describe("band", () => {
  it.each([[100, "green"], [75, "green"], [74.9, "yellow"], [55, "yellow"], [54, "orange"], [35, "orange"], [34, "red"], [0, "red"]])("%s -> %s", (n, b) =>
    expect(band(n)).toBe(b));
});

describe("sidebar", () => {
  it("shows a skeleton, then the scorecard with colours and quota; sends the user's profile", async () => {
    const send = mockWorker(happy());
    render(<App scrape={scrape} />);
    expect(screen.getByLabelText("Loading scores")).toBeInTheDocument();
    expect(await screen.findByText("82")).toBeInTheDocument();
    expect(screen.getByText("Great deal")).toBeInTheDocument(); // 82 -> green
    expect(screen.getByText("High risk")).toBeInTheDocument(); // risk 41 -> orange
    expect(screen.getByText("$612/mo")).toBeInTheDocument();
    expect(screen.getByText(/higher = safer/)).toBeInTheDocument(); // 67 must not read as "67% risky"
    expect(screen.getByText(/7 of 10 analyses left/)).toBeInTheDocument();
    const analyze = send.mock.calls.map((c) => c[0]).find((m) => m.type === "api" && m.path === "/api/v1/analyze");
    expect(analyze).toMatchObject({ body: { user_monthly_miles: 900, user_age_bracket: "25-34", price: 9500 } });
  });

  it("labels estimated scores when there was no VIN", async () => {
    mockWorker(happy({ score_components: { deal: { low_confidence: true }, risk: { excluded: [] }, inputs: { vin_decoded: false } } }));
    render(<App scrape={scrape} />);
    expect(await screen.findByText(/Estimated \(no VIN\)/)).toBeInTheDocument();
    expect(screen.getByText(/low confidence/)).toBeInTheDocument();
  });

  it("creates the profile row on first use (/auth/me 404), then re-reads it", async () => {
    let onboarded = false;
    const send = mockWorker({
      ...happy(),
      "GET /api/v1/auth/me": () => (onboarded ? ok({ email: "a@b.c", monthly_mileage_est: null, age_bracket: null }) : { ok: false, status: 404, error: "User not found" }),
      "POST /api/v1/auth/onboard": () => ((onboarded = true), ok({ created: true })),
    });
    render(<App scrape={scrape} />);
    expect(await screen.findByText("82")).toBeInTheDocument();
    expect(send).toHaveBeenCalledWith({ type: "api", method: "POST", path: "/api/v1/auth/onboard", body: { email: "a@b.c" } });
  });

  it("shows an offline error with a working Retry when the worker channel rejects", async () => {
    let dead = true;
    const routes = happy();
    mockWorker({ ...routes, "POST /api/v1/analyze": (m) => (dead ? Promise.reject(new Error("context invalidated")) : routes["POST /api/v1/analyze"]!(m)) });
    render(<App scrape={scrape} />);
    expect(await screen.findByText(/Can't reach the AutoAgent server/)).toBeInTheDocument();
    dead = false;
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("82")).toBeInTheDocument();
  });

  it("shows 'unable to read' for an unreadable page without calling the API", () => {
    const send = mockWorker({});
    render(<App scrape={{ ok: false, reason: "price not found" }} />);
    expect(screen.getByText("Unable to read this listing (price not found).")).toBeInTheDocument();
    expect(send).not.toHaveBeenCalled();
  });

  it.each([
    [{ ok: false, status: 429, error: "Rate limit exceeded: 10 per 1 hour" }, /hit the limit/],
    [{ ok: false, status: 503, error: "x", resetAt: "2026-10-13T00:00:00Z" }, /daily AI budget is used up/],
    [{ ok: false, status: 401, error: "Signed out", signedOut: true }, /Sign in from the AutoAgent toolbar/],
    [{ ok: false, status: 0, error: "Can't reach" }, /Can't reach the AutoAgent server/],
  ])("friendly error for %#", async (failure, text) => {
    mockWorker({ ...happy(), "POST /api/v1/analyze": () => failure });
    render(<App scrape={scrape} />);
    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it("shows an error with Retry (not a stuck spinner) when explain rejects", async () => {
    mockWorker({ ...happy(), "POST /api/v1/listings/L1/explain": () => Promise.reject(new Error("channel closed")) });
    render(<App scrape={scrape} />);
    await userEvent.click(await screen.findByText("Why these scores?"));
    expect(await screen.findByRole("button", { name: "Retry" })).toBeInTheDocument();
    expect(screen.queryByText("Explaining…")).not.toBeInTheDocument();
  });

  it("explains on demand, shows a cached explanation immediately", async () => {
    mockWorker({ ...happy(), "POST /api/v1/listings/L1/explain": () => ok({ cached: false, explanation: { narrative: "Para one.\n\nPara two." } }) });
    render(<App scrape={scrape} />);
    await userEvent.click(await screen.findByText("Why these scores?"));
    expect(await screen.findByText("Para two.")).toBeInTheDocument();

    mockWorker(happy({ explanation: { narrative: "Already cached." } }));
    render(<App scrape={scrape} />);
    expect(await screen.findByText("Already cached.")).toBeInTheDocument();
  });

  it("saves, and drafts a message with copy + mailto", async () => {
    const save = vi.fn(() => ({ ok: true, data: null }));
    mockWorker({
      ...happy(), "PUT /api/v1/listings/L1/save": save,
      "POST /api/v1/seller-draft/L1": () => ok({ channel: "craigslist", subject: "Re: Camry", body: "Would you take $8,900?", mailto_url: "mailto:?subject=x", counter_offer: 8900, market_avg: 9200, asks_for_vin: false }),
    });
    render(<App scrape={scrape} />);
    await userEvent.click(await screen.findByRole("button", { name: "Save listing" }));
    expect(await screen.findByRole("button", { name: "Saved ✓" })).toBeDisabled();
    expect(save).toHaveBeenCalledOnce();
    await userEvent.click(screen.getByRole("button", { name: "Draft message" }));
    expect(await screen.findByText("Would you take $8,900?")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open in email" })).toHaveAttribute("href", "mailto:?subject=x");
  });
});

describe("action bar", () => {
  it("re-enables the buttons when the extension channel rejects", async () => {
    const transport: Transport = { call: () => Promise.reject(new Error("port closed")), chat: () => () => {} };
    render(
      <TransportProvider value={transport}>
        <ActionBar listingId="L1" />
      </TransportProvider>,
    );
    await userEvent.click(screen.getByRole("button", { name: "Save listing" }));
    expect(await screen.findByText(/Something went wrong/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save listing" })).toBeEnabled();
  });
});

describe("copilot reducer", () => {
  const start: CopilotState = {
    messages: [{ role: "user", text: "q" }, { role: "assistant", text: "" }],
    tool: null, thinking: true, streaming: true, failure: null,
  };
  const run = (...events: ChatEvent[]) => events.reduce(reduce, start);

  it("streams tokens, drops pre-tool preamble, and records the turn id", () => {
    const s = run(
      { event: "token", data: { text: "Let me check. " } },
      { event: "tool_start", data: { name: "market_pricing" } },
      { event: "tool_end", data: { name: "market_pricing", ok: true } },
      { event: "token", data: { text: "It is " } },
      { event: "token", data: { text: "fairly priced." } },
      { event: "done", data: { turn_id: "T1", session_id: "S" } },
    );
    expect(s.messages[1]).toEqual({ role: "assistant", text: "It is fairly priced.", turnId: "T1" });
    expect(s).toMatchObject({ streaming: false, thinking: false, tool: null });
  });

  it("an error event drops the empty answer bubble but keeps the question", () => {
    const s = run({ event: "error", data: { message: "The copilot hit an error." } });
    expect(s.messages).toEqual([{ role: "user", text: "q" }]);
    expect(s.failure?.message).toBe("The copilot hit an error.");
  });

  it("shows the running tool, and removes the unanswered bubbles on a 429", () => {
    expect(run({ event: "tool_start", data: { name: "vin_lookup" } }).tool).toBe("vin_lookup");
    const s = run({ event: "http_error", data: { status: 429, error: "chat limit reached", resetAt: "2026-10-12T20:00:00Z" } });
    expect(s.messages).toEqual([]);
    expect(s.failure).toMatchObject({ kind: "rate_limited", resetAt: "2026-10-12T20:00:00Z" });
  });
});

describe("copilot drawer", () => {
  it("sends over a port, renders streamed events, and posts feedback", async () => {
    let onMessage: (e: ChatEvent) => void = () => {};
    const port = { postMessage: vi.fn(), disconnect: vi.fn(), onDisconnect: { addListener: vi.fn() }, onMessage: { addListener: (f: typeof onMessage) => (onMessage = f) } };
    const sendMessage = mockWorker(happy());
    vi.stubGlobal("chrome", { runtime: { sendMessage, connect: vi.fn(() => port) } });
    render(<App scrape={scrape} />);
    await userEvent.type(await screen.findByPlaceholderText("Is this a reliable car?"), "Reliable?");
    await userEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect(port.postMessage).toHaveBeenCalledWith({ listingId: "L1", message: "Reliable?", sessionId: undefined });
    expect(screen.getByText("Thinking…")).toBeInTheDocument();

    act(() => {
      onMessage({ event: "token", data: { text: "Pretty reliable." } });
      onMessage({ event: "done", data: { turn_id: "T1", session_id: "S1" } });
    });
    expect(screen.getByText("Pretty reliable.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Helpful" }));
    await waitFor(() =>
      expect(sendMessage).toHaveBeenCalledWith({ type: "api", method: "POST", path: "/api/v1/feedback", body: { copilot_turn_id: "T1", rating: 1 } }),
    );
  });
});
