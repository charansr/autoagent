import { useState } from "react";
import { client, toFailure, type Failure } from "./client";
import { ErrorState } from "./ui";

export function ExplainPanel({ listingId, initial }: { listingId: string; initial: string | null }) {
  const [text, setText] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);

  async function load() {
    setBusy(true);
    setFailure(null);
    const r = await client.explain(listingId);
    if (r.ok) setText(String(r.data.explanation.narrative ?? ""));
    else setFailure(toFailure(r));
    setBusy(false);
  }

  return (
    // Opening the panel is the user's request for an explanation, so it loads then (one LLM call,
    // cached server-side afterwards) instead of hiding a second "Explain" button inside it.
    <details
      className="rounded-lg border border-slate-200 p-3 text-sm"
      open={!!initial}
      onToggle={(e) => e.currentTarget.open && !text && !busy && void load()}
    >
      <summary className="cursor-pointer font-medium">Why these scores?</summary>
      <div className="mt-2 space-y-2">
        {text ? text.split(/\n{2,}/).map((p, i) => <p key={i}>{p}</p>) : busy && <p className="text-slate-500">Explaining…</p>}
        {failure && <ErrorState failure={failure} onRetry={load} />}
      </div>
    </details>
  );
}
