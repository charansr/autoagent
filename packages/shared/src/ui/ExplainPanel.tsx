import { useState } from "react";
import { toFailure, useClient, type Failure } from "../client";
import { ErrorState } from "./base";

export function ExplainPanel({ listingId, initial }: { listingId: string; initial: string | null }) {
  const client = useClient();
  const [text, setText] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);

  async function load() {
    setBusy(true);
    setFailure(null);
    try {
      const r = await client.explain(listingId);
      if (r.ok) setText(String(r.data.explanation.narrative ?? ""));
      else setFailure(toFailure(r));
    } catch (e) {
      setFailure({ kind: "offline", message: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }

  return (
    // Opening the panel is the user's request for an explanation, so it loads then (one LLM call,
    // cached server-side afterwards) instead of hiding a second "Explain" button inside it.
    <details
      className="rounded border border-line bg-paper px-4 py-3 text-sm text-ink"
      open={!!initial}
      onToggle={(e) => e.currentTarget.open && !text && !busy && void load()}
    >
      <summary className="cursor-pointer font-bold focus-visible:outline focus-visible:outline-2 focus-visible:outline-signal">
        Why these scores?
      </summary>
      <div className="mt-2 space-y-2 leading-relaxed">
        {text ? text.split(/\n{2,}/).map((p, i) => <p key={i}>{p}</p>) : busy && <p className="text-muted">Explaining…</p>}
        {failure && <ErrorState failure={failure} onRetry={load} />}
      </div>
    </details>
  );
}
