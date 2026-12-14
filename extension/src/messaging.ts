// Message contract between UI contexts (content script, popup) and the service worker.
// The service worker is the only place that holds tokens or calls the API (PRD §10).
import type { Transport } from "@autoagent/shared/client";
import type { ApiRequest as Request, ApiResult, ChatEvent, ChatStart, Method } from "@autoagent/shared/types";

export type { ApiResult, ChatEvent, ChatStart };

export type ApiRequest = Request & { type: "api" };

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

export function send<T>(msg: WorkerRequest): Promise<T> {
  return chrome.runtime.sendMessage(msg);
}

export function api<T>(method: Method, path: string, body?: unknown): Promise<ApiResult<T>> {
  return send<ApiResult<T>>({ type: "api", method, path, body });
}

/** The sidebar's transport: requests are messages to the worker, chat is a long-lived port. */
export const workerTransport: Transport = {
  call: api,
  chat(start: ChatStart, emit: (e: ChatEvent) => void) {
    const port = chrome.runtime.connect({ name: CHAT_PORT });
    port.onMessage.addListener((e: ChatEvent) => {
      emit(e);
      if (e.event === "done" || e.event === "error" || e.event === "http_error") port.disconnect();
    });
    port.postMessage(start);
    return () => port.disconnect();
  },
};
