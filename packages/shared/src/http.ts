import type { Auth } from "./auth";
import { parseSse } from "./sse";
import type { ApiRequest, ApiResult, ChatEvent, ChatStart } from "./types";

export interface ApiDeps {
  fetch: typeof fetch;
  auth: Auth;
  origin: string;
}

type Failure = Extract<ApiResult<never>, { ok: false }>;

// FastAPI errors come in three shapes: {detail: "msg"}, {detail: {error, reset_at}} (our 429/503
// gates) and slowapi's {error: "Rate limit exceeded: ..."}. Flatten them for the UI.
export async function toFailure(res: Response): Promise<Failure> {
  const body = await res.json().catch(() => ({}));
  const d = body.detail;
  const error =
    (typeof d === "string" ? d : d?.error) ?? (typeof body.error === "string" ? body.error : `HTTP ${res.status}`);
  return { ok: false, status: res.status, error, resetAt: d?.reset_at };
}

export function createApi(deps: ApiDeps) {
  /** Authorised fetch with one refresh-and-retry on 401. Returns null when signed out. */
  async function authed(path: string, init: RequestInit): Promise<Response | null> {
    for (const forceRefresh of [false, true]) {
      const token = await deps.auth.accessToken({ forceRefresh });
      if (!token) return null;
      const res = await deps.fetch(deps.origin + path, {
        ...init,
        headers: { ...init.headers, authorization: `Bearer ${token}` },
      });
      if (res.status !== 401) return res;
    }
    return null;
  }

  const signedOut: Failure = { ok: false, status: 401, error: "Signed out", signedOut: true };

  return {
    async call(req: ApiRequest & { type?: "api" }): Promise<ApiResult<unknown>> {
      // In the extension the caller is a privileged proxy: refuse anything but our own API surface.
      if (!req.path.startsWith("/api/v1/") || req.path.includes("..")) {
        return { ok: false, status: 400, error: "Path not allowed" };
      }
      try {
        const res = await authed(req.path, {
          method: req.method,
          headers: { "content-type": "application/json" },
          body: req.body === undefined ? undefined : JSON.stringify(req.body),
        });
        if (!res) return signedOut;
        if (!res.ok) return toFailure(res);
        return { ok: true, data: res.status === 204 ? null : await res.json() };
      } catch {
        return { ok: false, status: 0, error: "Can't reach the AutoAgent server" };
      }
    },

    /** Streams one copilot turn, relaying each SSE event to `emit`. */
    async chat(start: ChatStart, emit: (e: ChatEvent) => void, signal: AbortSignal): Promise<void> {
      try {
        const res = await authed(`/api/v1/chat/${encodeURIComponent(start.listingId)}`, {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ message: start.message, session_id: start.sessionId }),
          signal,
        });
        if (!res) return emit({ event: "http_error", data: { ...signedOut, error: signedOut.error } });
        if (!res.ok || !res.body) {
          const f = await toFailure(res);
          return emit({ event: "http_error", data: { status: f.status, error: f.error, resetAt: f.resetAt } });
        }
        let finished = false;
        for await (const m of parseSse(res.body)) {
          finished ||= m.event === "done" || m.event === "error";
          emit(m as ChatEvent);
        }
        // A proxy can close the stream cleanly half way; without this the UI would wait forever.
        if (!finished) emit({ event: "error", data: { message: "Connection lost. Please try again." } });
      } catch {
        if (!signal.aborted) emit({ event: "error", data: { message: "Connection lost. Please try again." } });
      }
    },
  };
}
export type Api = ReturnType<typeof createApi>;
