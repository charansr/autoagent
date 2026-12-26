import { useState } from "react";
import { toFailure, useClient, type Failure } from "../client";
import type { ApiResult, Schemas } from "../types";
import { Button, buttonClass, ErrorState } from "./base";

type Draft = Schemas["SellerDraft"];

export function ActionBar({ listingId, initialSaved = false }: { listingId: string; initialSaved?: boolean }) {
  const client = useClient();
  const [saved, setSaved] = useState(initialSaved);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState<"save" | "draft" | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);

  async function run<T>(kind: "save" | "draft", call: () => Promise<ApiResult<T>>, ok: (d: T) => void) {
    setBusy(kind);
    setFailure(null);
    try {
      const r = await call();
      if (r.ok) ok(r.data);
      else setFailure(toFailure(r));
    } catch {
      // The extension's message channel rejects if its service worker is torn down mid-call.
      setFailure({ kind: "other", message: "Something went wrong. Please try again." });
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-2">
      <div className="grid grid-cols-2 gap-2">
        <Button
          variant="secondary"
          disabled={busy !== null || saved}
          onClick={() => run("save", () => client.save(listingId), () => setSaved(true))}
        >
          {saved ? "Saved ✓" : "Save listing"}
        </Button>
        <Button
          disabled={busy !== null}
          onClick={() => run("draft", () => client.draft(listingId), (d) => (setDraft(d), setCopied(false)))}
        >
          {busy === "draft" ? "Drafting…" : "Draft message"}
        </Button>
      </div>
      {failure && <ErrorState failure={failure} />}
      {draft && (
        <div className="space-y-2 rounded border border-line bg-paper p-4 text-sm text-ink">
          <h3 className="font-bold">{draft.subject}</h3>
          <p className="whitespace-pre-wrap leading-relaxed">{draft.body}</p>
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => void navigator.clipboard.writeText(draft.body).then(() => setCopied(true))}>
              {copied ? "Copied" : "Copy message"}
            </Button>
            {draft.mailto_url && (
              <a className={buttonClass("secondary")} href={draft.mailto_url}>
                Open in email
              </a>
            )}
          </div>
          <p className="text-xs text-muted">AutoAgent never sends messages; review before you send.</p>
        </div>
      )}
    </div>
  );
}
