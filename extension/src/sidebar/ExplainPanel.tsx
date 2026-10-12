import { useState } from "react";
import { client, toFailure, type Failure } from "./client";
import { Button, ErrorState } from "./ui";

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
    <details className="rounded-lg border border-slate-200 p-3 text-sm" open={!!initial}>
      <summary className="cursor-pointer font-medium">Why these scores?</summary>
      <div className="mt-2 space-y-2">
        {text ? text.split(/\n{2,}/).map((p, i) => <p key={i}>{p}</p>) : <Button onClick={load} disabled={busy}>{busy ? "Explaining…" : "Explain my scores"}</Button>}
        {failure && <ErrorState failure={failure} onRetry={load} />}
      </div>
    </details>
  );
}
