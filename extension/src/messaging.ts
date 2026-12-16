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
    let finished = false;
    const lost = () => {
      if (!finished) emit({ event: "error", data: { message: "Connection lost" } });
      finished = true;
    };
    let port: chrome.runtime.Port;
    try {
      port = chrome.runtime.connect({ name: CHAT_PORT });
    } catch {
      lost(); // extension context invalidated
      return () => {};
    }
    port.onMessage.addListener((e: ChatEvent) => {
      emit(e);
      if (e.event === "done" || e.event === "error" || e.event === "http_error") {
        finished = true;
        port.disconnect();
      }
    });
    port.onDisconnect.addListener(lost); // worker restarted or died mid-stream
    port.postMessage(start);
    return () => {
      finished = true;
      port.disconnect();
    };
  },
};
