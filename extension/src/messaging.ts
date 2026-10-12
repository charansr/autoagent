// Message contract between UI contexts (content script, popup) and the service worker.
// The service worker is the only place that holds tokens or calls the API (PRD §10).

export type ApiResult<T> =
  | { ok: true; data: T }
  | { ok: false; status: number; error: string; resetAt?: string; signedOut?: boolean };

export interface ApiRequest {
  type: "api";
  method: "GET" | "POST" | "PUT" | "DELETE";
  /** Must start with /api/v1/ — the worker refuses anything else. */
  path: string;
  body?: unknown;
}

export type AuthRequest =
  | { type: "login"; email: string; password: string }
  | { type: "logout" }
  | { type: "auth_state" };

export interface AuthState {
  signedIn: boolean;
  email?: string;
}

export type WorkerRequest = ApiRequest | AuthRequest;

export const CHAT_PORT = "chat";
export interface ChatStart {
  listingId: string;
  message: string;
  sessionId?: string;
}

/** Events relayed over the chat port; mirrors the backend's SSE events plus a client-side failure. */
export type ChatEvent =
  | { event: "token"; data: { text: string } }
  | { event: "tool_start"; data: { name: string; args?: unknown } }
  | { event: "tool_end"; data: { name: string; ok: boolean } }
  | { event: "done"; data: { turn_id: string; session_id: string } }
  | { event: "error"; data: { message: string } }
  | { event: "http_error"; data: { status: number; error: string; resetAt?: string; signedOut?: boolean } };

export function send<T>(msg: WorkerRequest): Promise<T> {
  return chrome.runtime.sendMessage(msg);
}

export function api<T>(method: ApiRequest["method"], path: string, body?: unknown): Promise<ApiResult<T>> {
  return send<ApiResult<T>>({ type: "api", method, path, body });
}
