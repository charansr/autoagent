import { useState, type FormEvent } from "react";
import { useCopilot } from "../useCopilot";
import { Button, ErrorState, inputClass } from "./base";

export function CopilotDrawer({ listingId }: { listingId: string }) {
  const { state, send, rate } = useCopilot(listingId);
  const [draft, setDraft] = useState("");

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!draft.trim() || state.streaming) return;
    send(draft.trim());
    setDraft("");
  }

  const vote = "rounded px-2 py-0.5 text-xs text-muted hover:text-ink aria-pressed:bg-signal-soft aria-pressed:font-bold aria-pressed:text-signal-dark";

  return (
    <section aria-label="Ask AutoAgent" className="space-y-2 rounded border border-line bg-paper p-4 text-ink">
      <h2 className="text-sm font-bold">Ask AutoAgent</h2>
      <ul className="space-y-2 text-sm" aria-live="polite">
        {state.messages.map((m, i) => (
          <li key={i} className={m.role === "user" ? "text-right" : ""}>
            <div
              className={`inline-block max-w-full whitespace-pre-wrap rounded-md px-3 py-2 text-left leading-relaxed ${m.role === "user" ? "bg-ink text-white" : "bg-ground"}`}
            >
              {m.text || (m.role === "assistant" && i === state.messages.length - 1 ? "…" : "")}
            </div>
            {m.turnId && (
              <div className="mt-1 flex gap-1">
                <button className={vote} aria-pressed={m.rating === 1} onClick={() => void rate(m.turnId!, 1)}>
                  Helpful
                </button>
                <button className={vote} aria-pressed={m.rating === -1} onClick={() => void rate(m.turnId!, -1)}>
                  Not helpful
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {state.tool && <p className="text-xs text-muted">Using {state.tool}…</p>}
      {state.thinking && !state.tool && <p className="text-xs text-muted">Thinking…</p>}
      {state.failure && <ErrorState failure={state.failure} />}
      <form onSubmit={submit} className="flex gap-2">
        <input
          aria-label="Your question"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Is this a reliable car?"
          maxLength={2000}
          className={`min-w-0 flex-1 ${inputClass}`}
        />
        <Button type="submit" disabled={state.streaming}>
          Ask
        </Button>
      </form>
    </section>
  );
}
