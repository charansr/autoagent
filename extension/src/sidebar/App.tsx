import { useState } from "react";
import type { ScrapeResult } from "../scrapers";
import { ActionBar } from "./ActionBar";
import { CopilotDrawer } from "./CopilotDrawer";
import { ExplainPanel } from "./ExplainPanel";
import { ScoreCard } from "./ScoreCard";
import { ErrorState, Skeleton } from "./ui";
import { useAnalysis } from "./useAnalysis";

export function App({ scrape }: { scrape: ScrapeResult }) {
  const [open, setOpen] = useState(true);
  const { state, retry } = useAnalysis(scrape);

  return (
    <aside className="fixed right-3 top-16 z-[2147483647] w-80 max-h-[calc(100vh-5rem)] overflow-y-auto rounded-xl bg-white p-3 font-sans text-slate-900 shadow-2xl ring-1 ring-slate-300">
      <header className="mb-2 flex items-center justify-between">
        <h1 className="text-base font-bold">AutoAgent</h1>
        <button aria-label={open ? "Collapse" : "Expand"} onClick={() => setOpen(!open)}>{open ? "−" : "+"}</button>
      </header>
      {open && (
        <div className="space-y-3">
          {state.status === "loading" && <Skeleton />}
          {state.status === "unreadable" && <ErrorState failure={{ kind: "other", message: `Unable to read this listing (${state.reason}).` }} />}
          {state.status === "error" && <ErrorState failure={state.failure} onRetry={retry} />}
          {state.status === "ready" && (
            <>
              <ScoreCard listing={state.listing} />
              <ExplainPanel listingId={state.listing.id} initial={(state.listing.explanation?.narrative as string | undefined) ?? null} />
              <ActionBar listingId={state.listing.id} />
              <CopilotDrawer listingId={state.listing.id} />
              {state.quota && (
                <p className="text-center text-xs text-slate-500">
                  {state.quota.analyze_remaining} of {state.quota.analyze_limit} analyses left this hour
                </p>
              )}
            </>
          )}
        </div>
      )}
    </aside>
  );
}
