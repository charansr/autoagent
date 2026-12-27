import { afterEach, describe, expect, it, vi } from "vitest";
import { createApi } from "@autoagent/shared/http";
import { createAuth, type Session } from "@autoagent/shared/auth";
import { parseSse } from "@autoagent/shared/sse";
import { workerTransport, type ChatEvent } from "../src/messaging";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function memoryStore(initial: Session | null) {
  let s = initial;
  return { get: async () => s, set: async (v: Session | null) => void (s = v), peek: () => s };
}
const session = (over: Partial<Session> = {}): Session => ({
  access_token: "old", refresh_token: "r1", expires_at: 10_000, email: "a@b.c", ...over,
});
const tokenResponse = (access: string) => json({ access_token: access, refresh_token: "r2", expires_in: 3600, user: { email: "a@b.c" } });

function setup(initial: Session | null, fetchImpl: typeof fetch, now = 1000) {
  const store = memoryStore(initial);
  const auth = createAuth({ fetch: fetchImpl, store, supabaseUrl: "https://s.test", anonKey: "anon", now: () => now });
  return { store, auth, api: createApi({ fetch: fetchImpl, auth, origin: "https://api.test" }) };
}

function streamOf(...chunks: string[]) {
  const enc = new TextEncoder();
  return new ReadableStream<Uint8Array>({
    start(c) {
      chunks.forEach((x) => c.enqueue(enc.encode(x)));
      c.close();
    },
  });
}

describe("parseSse", () => {
  it("handles events split across chunks, heartbeats and multiple events per chunk", async () => {
    const body = streamOf(
      'event: token\ndata: {"text":"He',
      'llo"}\n\n: heartbeat\n\nevent: tool_start\ndata: {"name":"vin_lookup"}\n\nevent: done\n',
      'data: {"turn_id":"t","session_id":"s"}\n\n',
    );
    const out = [];
    for await (const m of parseSse(body)) out.push(m);
    expect(out).toEqual([
      { event: "token", data: { text: "Hello" } },
      { event: "tool_start", data: { name: "vin_lookup" } },
      { event: "done", data: { turn_id: "t", session_id: "s" } },
    ]);
  });
});

describe("parseSse robustness", () => {
  it("skips a malformed data line and flushes a final message without a trailing blank line", async () => {
    const out = [];
    for await (const m of parseSse(streamOf('event: token\ndata: {oops\n\nevent: done\ndata: {"a":1}'))) out.push(m);
    expect(out).toEqual([{ event: "done", data: { a: 1 } }]);
  });
});

describe("chat stream", () => {
  it("reports an error when the connection closes before the answer is complete", async () => {
    const { api } = setup(session(), async () => new Response(streamOf('event: token\ndata: {"text":"Hel"}\n\n')));
    const events: ChatEvent[] = [];
    await api.chat({ listingId: "l1", message: "hi" }, (e) => events.push(e), new AbortController().signal);
    expect(events.map((e) => e.event)).toEqual(["token", "error"]);
  });
});

describe("auth", () => {
  it("login stores the session; a bad password returns the server message", async () => {
    const ok = setup(null, vi.fn(async () => tokenResponse("tok")) as never);
    expect(await ok.auth.login("a@b.c", "pw")).toEqual({ ok: true });
    expect(ok.store.peek()).toMatchObject({ access_token: "tok", refresh_token: "r2", expires_at: 4600 });

    const bad = setup(null, vi.fn(async () => json({ error_description: "Invalid login credentials" }, 400)) as never);
    expect(await bad.auth.login("a@b.c", "x")).toEqual({ ok: false, error: "Invalid login credentials" });
    expect(bad.store.peek()).toBeNull();
  });

  it("returns a fresh token as-is and refreshes one that is about to expire", async () => {
    const f = vi.fn(async () => tokenResponse("new"));
    const fresh = setup(session({ expires_at: 5000 }), f as never);
    expect(await fresh.auth.accessToken()).toBe("old");
    expect(f).not.toHaveBeenCalled();

    const stale = setup(session({ expires_at: 1030 }), f as never); // 30s left < 60s margin
    expect(await stale.auth.accessToken()).toBe("new");
    expect(stale.store.peek()?.refresh_token).toBe("r2");
  });

  it("shares one refresh between concurrent callers (refresh tokens are single-use)", async () => {
    const f = vi.fn(async () => tokenResponse("new"));
    const { auth } = setup(session({ expires_at: 1000 }), f as never);
    await Promise.all([auth.accessToken(), auth.accessToken(), auth.accessToken()]);
    expect(f).toHaveBeenCalledTimes(1);
  });

  it("signs out when the refresh is rejected", async () => {
    const { auth, store } = setup(session({ expires_at: 1000 }), vi.fn(async () => json({}, 400)) as never);
    expect(await auth.accessToken()).toBeNull();
    expect(store.peek()).toBeNull();
  });
});

describe("refresh failures", () => {
  it.each([[() => json({}, 500)], [() => json({}, 429)], [() => Promise.reject(new TypeError("offline"))]])(
    "keeps the session on a transient failure (%#)",
    async (res) => {
      const { auth, store } = setup(session({ expires_at: 1000 }), vi.fn(async () => res()) as never);
      expect(await auth.accessToken()).toBeNull();
      expect(store.peek()).not.toBeNull();
    },
  );
  it("signs out on 401", async () => {
    const { auth, store } = setup(session({ expires_at: 1000 }), vi.fn(async () => json({}, 401)) as never);
    expect(await auth.accessToken()).toBeNull();
    expect(store.peek()).toBeNull();
  });
});

describe("auth network failures", () => {
  const down = vi.fn(async () => Promise.reject(new TypeError("Failed to fetch")));
  it("login and signup return an error result instead of throwing", async () => {
    const { auth } = setup(null, down as never);
    expect(await auth.login("a@b.c", "pw")).toMatchObject({ ok: false });
    expect(await auth.signup("a@b.c", "pw")).toMatchObject({ ok: false });
  });
});

describe("api", () => {
  const live = session({ expires_at: 9999 });

  it("sends the bearer token and returns data", async () => {
    const f = vi.fn(async () => json({ hello: 1 }));
    const { api } = setup(live, f as never);
    expect(await api.call({ type: "api", method: "GET", path: "/api/v1/quota" })).toEqual({ ok: true, data: { hello: 1 } });
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("https://api.test/api/v1/quota");
    expect((init.headers as Record<string, string>).authorization).toBe("Bearer old");
  });

  it("refuses paths outside /api/v1/", async () => {
    const f = vi.fn();
    const { api } = setup(live, f as never);
    const r = await api.call({ type: "api", method: "GET", path: "/health" });
    expect(r).toMatchObject({ ok: false, status: 400 });
    expect(f).not.toHaveBeenCalled();
  });

  it("is signed out without a session", async () => {
    const { api } = setup(null, vi.fn() as never);
    expect(await api.call({ type: "api", method: "GET", path: "/api/v1/quota" })).toMatchObject({ ok: false, signedOut: true });
  });

  it("refreshes once on 401 and retries", async () => {
    const f = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.includes("/auth/v1/token")) return tokenResponse("new");
      const bearer = (init?.headers as Record<string, string>).authorization;
      return bearer === "Bearer new" ? json({ ok: 1 }) : json({ detail: "Invalid token" }, 401);
    });
    const { api } = setup(live, f as never);
    expect(await api.call({ type: "api", method: "GET", path: "/api/v1/quota" })).toEqual({ ok: true, data: { ok: 1 } });
  });

  it.each([
    [json({ detail: { error: "daily LLM budget reached", reset_at: "2026-10-13T00:00:00+00:00" } }, 503), 503, "daily LLM budget reached", "2026-10-13T00:00:00+00:00"],
    [json({ error: "Rate limit exceeded: 10 per 1 hour" }, 429), 429, "Rate limit exceeded: 10 per 1 hour", undefined],
    [json({ detail: "Listing not found" }, 404), 404, "Listing not found", undefined],
  ])("flattens error bodies (%#)", async (res, status, error, resetAt) => {
    const { api } = setup(live, vi.fn(async () => res) as never);
    expect(await api.call({ type: "api", method: "POST", path: "/api/v1/analyze" })).toEqual({ ok: false, status, error, resetAt });
  });

  it("reports an unreachable server", async () => {
    const { api } = setup(live, vi.fn(async () => Promise.reject(new TypeError("fail"))) as never);
    expect(await api.call({ type: "api", method: "GET", path: "/api/v1/quota" })).toMatchObject({ ok: false, status: 0 });
  });

  it("relays chat events, and http errors as an event", async () => {
    const sse = new Response(streamOf('event: token\ndata: {"text":"Hi"}\n\nevent: done\ndata: {"turn_id":"t","session_id":"s"}\n\n'), { status: 200 });
    const got: ChatEvent[] = [];
    await setup(live, vi.fn(async () => sse) as never).api.chat({ listingId: "L", message: "hi" }, (e) => got.push(e), new AbortController().signal);
    expect(got.map((e) => e.event)).toEqual(["token", "done"]);

    const err: ChatEvent[] = [];
    const limited = json({ detail: { error: "chat limit reached", reset_at: "2026-10-12T20:00:00+00:00" } }, 429);
    await setup(live, vi.fn(async () => limited) as never).api.chat({ listingId: "L", message: "hi" }, (e) => err.push(e), new AbortController().signal);
    expect(err).toEqual([{ event: "http_error", data: { status: 429, error: "chat limit reached", resetAt: "2026-10-12T20:00:00+00:00" } }]);
  });
});

describe("service worker listeners", () => {
  async function boot() {
    vi.resetModules();
    const l: { msg?: (...a: any[]) => unknown; connect?: (...a: any[]) => unknown } = {}; // eslint-disable-line @typescript-eslint/no-explicit-any
    vi.stubGlobal("chrome", {
      runtime: { id: "me", onMessage: { addListener: (f: never) => (l.msg = f) }, onConnect: { addListener: (f: never) => (l.connect = f) } },
      storage: { session: { get: async () => Promise.reject(new Error("boom")), set: async () => {}, remove: async () => {} } },
    });
    await import("../src/background/service_worker");
    return l;
  }
  afterEach(() => vi.unstubAllGlobals());

  const popup = { id: "me", url: "chrome-extension://me/popup.html" };
  const content = { id: "me", url: "https://www.cars.com/vehicledetail/1" };

  it("ignores messages from other extensions", async () => {
    const l = await boot();
    const reply = vi.fn();
    expect(l.msg!({ type: "auth_state" }, { id: "other", url: "chrome-extension://other/x.html" }, reply)).toBeFalsy();
    expect(reply).not.toHaveBeenCalled();
  });

  it("lets only extension pages log in or out, not content scripts", async () => {
    const l = await boot();
    for (const type of ["login", "logout"]) {
      const reply = vi.fn();
      l.msg!({ type, email: "a", password: "b" }, content, reply);
      await vi.waitFor(() => expect(reply).toHaveBeenCalledWith({ ok: false, error: "Not allowed" }));
    }
    const reply = vi.fn();
    l.msg!({ type: "logout" }, popup, reply);
    await vi.waitFor(() => expect(reply).toHaveBeenCalledWith(undefined)); // logout ran
  });

  it("ignores chat ports from other extensions", async () => {
    const l = await boot();
    const port = { name: "chat", sender: { id: "other" }, onDisconnect: { addListener: vi.fn() }, onMessage: { addListener: vi.fn() } };
    l.connect!(port);
    expect(port.onMessage.addListener).not.toHaveBeenCalled();
  });

  it("replies with an error when a handler throws, instead of never replying", async () => {
    const l = await boot();
    const reply = vi.fn();
    l.msg!({ type: "auth_state" }, { id: "me", url: "chrome-extension://me/popup.html" }, reply);
    await vi.waitFor(() => expect(reply).toHaveBeenCalledWith({ ok: false, error: "boom" }));
  });
});

describe("workerTransport.chat", () => {
  afterEach(() => vi.unstubAllGlobals());
  const start = { listingId: "L", message: "hi" };

  it("emits an error when the port disconnects before a terminal event", () => {
    let onDisconnect!: () => void;
    const port = {
      onMessage: { addListener: vi.fn() },
      onDisconnect: { addListener: (f: () => void) => (onDisconnect = f) },
      postMessage: vi.fn(),
      disconnect: vi.fn(),
    };
    vi.stubGlobal("chrome", { runtime: { connect: () => port } });
    const got: ChatEvent[] = [];
    workerTransport.chat(start, (e) => got.push(e));
    onDisconnect();
    expect(got).toEqual([{ event: "error", data: { message: "Connection lost" } }]);
  });

  it("emits an error when connect throws", () => {
    vi.stubGlobal("chrome", { runtime: { connect: () => { throw new Error("context invalidated"); } } });
    const got: ChatEvent[] = [];
    workerTransport.chat(start, (e) => got.push(e));
    expect(got).toEqual([{ event: "error", data: { message: "Connection lost" } }]);
  });
});
