import { useCallback, useEffect, useRef, useState } from "react";
import { CHAT_PORT, type ChatEvent, type ChatStart } from "../messaging";
import { client, type Failure } from "./client";

export interface Message {
  role: "user" | "assistant";
  text: string;
  turnId?: string;
  rating?: 1 | -1;
}

export interface CopilotState {
  messages: Message[];
  /** Tool the copilot is currently running (e.g. "market_pricing"), for the "using ..." line. */
  tool: string | null;
  /** True from send until the first token arrives. */
  thinking: boolean;
  streaming: boolean;
  failure: Failure | null;
}

const empty: CopilotState = { messages: [], tool: null, thinking: false, streaming: false, failure: null };

/** Reducer for one SSE event; pure so the stream logic is testable without a port. */
export function reduce(s: CopilotState, e: ChatEvent): CopilotState {
  const msgs = s.messages;
  const last = msgs[msgs.length - 1];
  const patchLast = (p: Partial<Message>) => [...msgs.slice(0, -1), { ...last!, ...p }];
  switch (e.event) {
    case "token":
      return { ...s, thinking: false, tool: null, messages: patchLast({ text: last!.text + e.data.text }) };
    case "tool_start":
      // Text written before a tool call is a preamble, not the answer: drop it so the final
      // answer isn't glued onto it (known Phase 3 behaviour).
      return { ...s, tool: e.data.name, thinking: false, messages: patchLast({ text: "" }) };
    case "tool_end":
      return { ...s, tool: null, thinking: true };
    case "done":
      return { ...s, thinking: false, tool: null, streaming: false, messages: patchLast({ turnId: e.data.turn_id }) };
    case "error":
      return {
        ...s, thinking: false, tool: null, streaming: false,
        // keep any partial answer, but don't leave an empty assistant bubble spinning on "…"
        messages: last?.role === "assistant" && !last.text ? msgs.slice(0, -1) : msgs,
        failure: { kind: "other", message: e.data.message },
      }; // fmt: skip
    case "http_error": {
      const d = e.data;
      const kind = d.signedOut ? "signed_out" : d.status === 429 ? "rate_limited" : d.status === 503 ? "unavailable" : "other";
      return {
        ...s, thinking: false, tool: null, streaming: false,
        messages: msgs.slice(0, -2), // remove the unanswered user + empty assistant bubbles
        failure: { kind, message: d.error, resetAt: d.resetAt },
      }; // fmt: skip
    }
  }
}

export function useCopilot(listingId: string) {
  const [state, setState] = useState<CopilotState>(empty);
  const port = useRef<chrome.runtime.Port | null>(null);
  const sessionId = useRef<string | undefined>(undefined);

  useEffect(() => () => port.current?.disconnect(), []);

  const send = useCallback(
    (message: string) => {
      port.current?.disconnect();
      const p = chrome.runtime.connect({ name: CHAT_PORT });
      port.current = p;
      p.onMessage.addListener((e: ChatEvent) => {
        if (e.event === "done") sessionId.current = e.data.session_id;
        setState((s) => reduce(s, e));
        if (e.event === "done" || e.event === "error" || e.event === "http_error") p.disconnect();
      });
      setState((s) => ({
        ...s, failure: null, thinking: true, streaming: true,
        messages: [...s.messages, { role: "user", text: message }, { role: "assistant", text: "" }],
      })); // fmt: skip
      const start: ChatStart = { listingId, message, sessionId: sessionId.current };
      p.postMessage(start);
    },
    [listingId],
  );

  const rate = useCallback(async (turnId: string, rating: 1 | -1) => {
    setState((s) => ({ ...s, messages: s.messages.map((m) => (m.turnId === turnId ? { ...m, rating } : m)) }));
    await client.feedback(turnId, rating);
  }, []);

  return { state, send, rate };
}
