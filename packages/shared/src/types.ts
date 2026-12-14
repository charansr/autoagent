// The contract between the UI and whatever carries its requests: the extension's service worker,
// or a direct fetch in the web app.
import type { components } from "../../api-types/api";

export type Schemas = components["schemas"];

export type ApiResult<T> =
  | { ok: true; data: T }
  | { ok: false; status: number; error: string; resetAt?: string; signedOut?: boolean };

export type Method = "GET" | "POST" | "PUT" | "DELETE";

export interface ApiRequest {
  method: Method;
  /** Must start with /api/v1/. */
  path: string;
  body?: unknown;
}

export interface ChatStart {
  listingId: string;
  message: string;
  sessionId?: string;
}

/** Events of one copilot turn: the backend's SSE events plus a client-side HTTP failure. */
export type ChatEvent =
  | { event: "token"; data: { text: string } }
  | { event: "tool_start"; data: { name: string; args?: unknown } }
  | { event: "tool_end"; data: { name: string; ok: boolean } }
  | { event: "done"; data: { turn_id: string; session_id: string } }
  | { event: "error"; data: { message: string } }
  | { event: "http_error"; data: { status: number; error: string; resetAt?: string; signedOut?: boolean } };
