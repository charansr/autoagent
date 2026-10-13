// Local stand-in for the AutoAgent API and Supabase Auth, so the hermetic e2e needs no network.
// Control plane: POST /__reset, POST /__scenario {...}, GET /__requests.
import { createServer } from "node:http";

const PORT = 8765;
const TOKEN = "stub-access";
let requests = [];
let scenario = {};

const listing = (over = {}) => ({
  id: "L1", platform: "craigslist", title: "t", price: 5500, year: 2007, make: "Toyota", model: "Camry",
  mileage: 158635, description: "d", status: "active",
  scores: { deal_score: 82, risk_score: 41, monthly_cost: 612.4 },
  score_components: { deal: { low_confidence: false }, risk: { excluded: [] }, inputs: { vin_decoded: true } },
  explanation: null, ...over,
});

const json = (res, status, body) => {
  res.writeHead(status, { "content-type": "application/json" });
  res.end(body === undefined ? "" : JSON.stringify(body));
};
const readBody = (req) => new Promise((r) => { let d = ""; req.on("data", (c) => (d += c)); req.on("end", () => r(d ? JSON.parse(d) : undefined)); });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

createServer(async (req, res) => {
  const url = new URL(req.url, `http://localhost:${PORT}`);
  const body = await readBody(req);
  const path = url.pathname;

  if (path === "/__reset") { requests = []; scenario = {}; return json(res, 200, {}); }
  if (path === "/__scenario") { scenario = { ...scenario, ...body }; return json(res, 200, {}); }
  if (path === "/__requests") return json(res, 200, requests);
  requests.push({ method: req.method, path, body });

  if (path === "/supabase/auth/v1/token") {
    const ok = url.searchParams.get("grant_type") === "refresh_token" || (body.email === "test@example.com" && body.password === "pw");
    return ok
      ? json(res, 200, { access_token: TOKEN, refresh_token: "r", expires_in: 3600, user: { email: "test@example.com" } })
      : json(res, 400, { error_description: "Invalid login credentials" });
  }
  if (req.headers.authorization !== `Bearer ${TOKEN}`) return json(res, 401, { detail: "Invalid token" });

  if (path === "/api/v1/auth/onboard") { scenario.onboarded = true; return json(res, 200, { created: true }); }
  if (path === "/api/v1/auth/me" && scenario.needsOnboard && !scenario.onboarded) return json(res, 404, { detail: "User not found" });
  if (path === "/api/v1/auth/me") return json(res, 200, { email: "test@example.com", monthly_mileage_est: 900, age_bracket: "25-34" });
  if (path === "/api/v1/quota") return json(res, 200, { analyze_limit: 10, analyze_remaining: 7 });
  if (path === "/api/v1/analyze") {
    if (scenario.analyze === 429) return json(res, 429, { error: "Rate limit exceeded: 10 per 1 hour" });
    if (scenario.analyze === 503) return json(res, 503, { detail: { error: "daily LLM budget reached", reset_at: "2026-10-13T00:00:00+00:00" } });
    return json(res, 200, { cached: false, listing_id: "L1", scores: {} });
  }
  if (path === "/api/v1/listings/L1") return json(res, 200, listing(scenario.noVin ? { score_components: { deal: { low_confidence: true }, risk: { excluded: ["rag"] }, inputs: { vin_decoded: false } } } : {}));
  if (path === "/api/v1/listings/L1/explain") return json(res, 200, { cached: false, explanation: { narrative: "Deal paragraph.\n\nRisk paragraph.\n\nCost paragraph." } });
  if (path === "/api/v1/listings/L1/save") return json(res, 204);
  if (path === "/api/v1/seller-draft/L1") return json(res, 200, { channel: "craigslist", subject: "Re: 2007 Camry", body: "Would you take $5,000?", mailto_url: "mailto:?subject=x", counter_offer: 5000, market_avg: 5300, asks_for_vin: false });
  if (path === "/api/v1/feedback") return json(res, 204);
  if (path === "/api/v1/chat/L1") {
    if (scenario.chat === 429) return json(res, 429, { detail: { error: "chat limit reached", reset_at: "2026-10-12T20:00:00+00:00" } });
    res.writeHead(200, { "content-type": "text/event-stream" });
    const ev = (e, d) => res.write(`event: ${e}\ndata: ${JSON.stringify(d)}\n\n`);
    ev("token", { text: "Let me check. " }); await sleep(150);
    ev("tool_start", { name: "market_pricing" }); await sleep(300);
    ev("tool_end", { name: "market_pricing", ok: true }); await sleep(100);
    res.write(": heartbeat\n\n");
    for (const t of ["It is ", "fairly priced."]) { ev("token", { text: t }); await sleep(100); }
    ev("done", { turn_id: "T1", session_id: "S1" });
    return res.end();
  }
  json(res, 404, { detail: `stub has no ${req.method} ${path}` });
}).listen(PORT, () => console.log(`stub on ${PORT}`));
