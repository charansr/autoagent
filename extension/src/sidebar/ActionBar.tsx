import type { components } from "@api-types";
import { useState } from "react";
import { client, toFailure, type Failure } from "./client";
import { Button, ErrorState } from "./ui";

type Draft = components["schemas"]["SellerDraft"];

export function ActionBar({ listingId }: { listingId: string }) {
  const [saved, setSaved] = useState(false);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState<"save" | "draft" | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);

  async function run<T>(kind: "save" | "draft", call: () => Promise<import("../messaging").ApiResult<T>>, ok: (d: T) => void) {
    setBusy(kind);
    setFailure(null);
    const r = await call();
    if (r.ok) ok(r.data);
    else setFailure(toFailure(r));
    setBusy(null);
  }

  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        <Button disabled={busy !== null || saved} onClick={() => run("save", () => client.save(listingId), () => setSaved(true))}>
          {saved ? "Saved ✓" : "Save listing"}
        </Button>
        <Button disabled={busy !== null} onClick={() => run("draft", () => client.draft(listingId), setDraft)}>
          {busy === "draft" ? "Drafting…" : "Draft message"}
        </Button>
      </div>
      {failure && <ErrorState failure={failure} />}
      {draft && (
        <div className="space-y-2 rounded-lg border border-slate-200 p-3 text-sm">
          <div className="font-medium">{draft.subject}</div>
          <pre className="whitespace-pre-wrap font-sans">{draft.body}</pre>
          <div className="flex gap-2">
            <Button onClick={() => void navigator.clipboard.writeText(draft.body)}>Copy</Button>
            {draft.mailto_url && (
              <a className="rounded-md bg-slate-200 px-3 py-1.5 text-sm font-medium" href={draft.mailto_url}>
                Open in email
              </a>
            )}
          </div>
          <p className="text-xs text-slate-500">AutoAgent never sends messages; review before you send.</p>
        </div>
      )}
    </div>
  );
}
