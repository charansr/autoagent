import { useState } from "react";
import { ErrorState } from "./ui";
import { useCopilot } from "./useCopilot";
import { Button } from "./ui";

export function CopilotDrawer({ listingId }: { listingId: string }) {
  const { state, send, rate } = useCopilot(listingId);
  const [draft, setDraft] = useState("");

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!draft.trim() || state.streaming) return;
    send(draft.trim());
    setDraft("");
  }

  return (
    <section aria-label="Ask AutoAgent" className="space-y-2 rounded-lg border border-slate-200 p-3">
      <h2 className="text-sm font-semibold">Ask AutoAgent</h2>
      <ul className="space-y-2 text-sm">
        {state.messages.map((m, i) => (
          <li key={i} className={m.role === "user" ? "text-right" : ""}>
            <div className={`inline-block max-w-full whitespace-pre-wrap rounded-lg px-3 py-2 text-left ${m.role === "user" ? "bg-slate-900 text-white" : "bg-slate-100"}`}>
              {m.text || (m.role === "assistant" && i === state.messages.length - 1 ? "…" : "")}
            </div>
            {m.turnId && (
              <div className="mt-1 flex gap-1 text-xs">
                <button aria-label="Helpful" aria-pressed={m.rating === 1} onClick={() => void rate(m.turnId!, 1)}>👍</button>
                <button aria-label="Not helpful" aria-pressed={m.rating === -1} onClick={() => void rate(m.turnId!, -1)}>👎</button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {state.tool && <p className="text-xs text-slate-500">Using {state.tool}…</p>}
      {state.thinking && !state.tool && <p className="text-xs text-slate-500">Thinking…</p>}
      {state.failure && <ErrorState failure={state.failure} />}
      <form onSubmit={submit} className="flex gap-2">
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Is this a reliable car?"
          maxLength={2000}
          className="min-w-0 flex-1 rounded-md border border-slate-300 px-2 py-1.5 text-sm"
        />
        <Button type="submit" disabled={state.streaming}>Ask</Button>
      </form>
    </section>
  );
}
