import { TransportProvider } from "@autoagent/shared/client";
import { ActionBar } from "@autoagent/shared/ui/ActionBar";
import { ErrorState, Skeleton } from "@autoagent/shared/ui/base";
import { CopilotDrawer } from "@autoagent/shared/ui/CopilotDrawer";
import { ExplainPanel } from "@autoagent/shared/ui/ExplainPanel";
import { ScoreCard } from "@autoagent/shared/ui/ScoreCard";
import { useState } from "react";
import { workerTransport } from "../messaging";
import type { ScrapeResult } from "../scrapers";
import { useAnalysis } from "./useAnalysis";

export function App({ scrape }: { scrape: ScrapeResult }) {
  return (
    <TransportProvider value={workerTransport}>
      <Sidebar scrape={scrape} />
    </TransportProvider>
  );
}

function Sidebar({ scrape }: { scrape: ScrapeResult }) {
  const [open, setOpen] = useState(true);
  const { state, retry } = useAnalysis(scrape);

  return (
    <aside className="fixed right-3 top-16 z-[2147483647] max-h-[calc(100vh-5rem)] w-[22rem] overflow-y-auto rounded-md bg-ground font-sans text-sm text-ink shadow-2xl ring-1 ring-ink/20">
      <header className="sticky top-0 z-10 flex items-center justify-between bg-ink px-4 py-2.5 text-white">
        <h1 className="text-base font-black">AutoAgent</h1>
        <button
          aria-label={open ? "Collapse" : "Expand"}
          aria-expanded={open}
          className="grid h-6 w-6 place-items-center rounded text-lg leading-none hover:bg-white/15 focus-visible:outline focus-visible:outline-2 focus-visible:outline-white"
          onClick={() => setOpen(!open)}
        >
          {open ? "−" : "+"}
        </button>
      </header>
      {open && (
        <div className="space-y-3 p-3">
          {state.status === "loading" && <Skeleton />}
          {state.status === "unreadable" && <ErrorState failure={{ kind: "other", message: `Unable to read this listing (${state.reason}).` }} />}
          {state.status === "error" && <ErrorState failure={state.failure} onRetry={retry} />}
          {state.status === "ready" && (
            <>
              <ScoreCard listing={state.listing} />
              <ExplainPanel listingId={state.listing.id} initial={(state.listing.explanation?.narrative as string | undefined) ?? null} />
              <ActionBar listingId={state.listing.id} initialSaved={state.listing.saved} />
              <CopilotDrawer listingId={state.listing.id} />
              {state.quota && (
                <p className="text-center text-xs text-muted">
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
