import { useClient } from "@autoagent/shared/client";
import { ActionBar } from "@autoagent/shared/ui/ActionBar";
import { ErrorState, Skeleton } from "@autoagent/shared/ui/base";
import { CopilotDrawer } from "@autoagent/shared/ui/CopilotDrawer";
import { ExplainPanel } from "@autoagent/shared/ui/ExplainPanel";
import { ScoreCard } from "@autoagent/shared/ui/ScoreCard";
import { useCallback } from "react";
import { Link, useParams } from "react-router-dom";
import { useLoad } from "../../lib/useLoad";
import { safeUrl } from "./safeUrl";

export function ListingPage() {
  const id = useParams().id!;
  // key: moving to another listing must not carry over chat, draft or saved state.
  return <Listing key={id} id={id} />;
}

function Listing({ id }: { id: string }) {
  const client = useClient();
  const { data, failure, retry } = useLoad(useCallback(() => client.listing(id), [client, id]));
  if (failure) return <ErrorState failure={failure} onRetry={retry} />;
  if (!data) return <Skeleton label="Loading listing" />;
  const url = safeUrl(data.url);

  return (
    <div className="space-y-4">
      <nav className="flex flex-wrap justify-between gap-2 text-sm font-bold text-signal">
        <Link className="hover:underline" to="/cars">
          Back to saved cars
        </Link>
        {url && (
          <a className="hover:underline" href={url} target="_blank" rel="noreferrer noopener">
            View the original listing
          </a>
        )}
      </nav>
      <h1 className="text-2xl font-black">{data.title}</h1>
      <div className="grid items-start gap-4 md:grid-cols-[22rem_1fr]">
        <div className="space-y-3">
          <ScoreCard listing={data} />
          <ActionBar listingId={id} initialSaved={data.saved} />
        </div>
        <div className="space-y-3">
          <ExplainPanel listingId={id} initial={(data.explanation?.narrative as string | undefined) ?? null} />
          <CopilotDrawer listingId={id} />
          <details className="rounded border border-line bg-paper px-4 py-3 text-sm">
            <summary className="cursor-pointer font-bold">Seller's description</summary>
            <p className="mt-2 whitespace-pre-wrap leading-relaxed">{data.description}</p>
          </details>
        </div>
      </div>
    </div>
  );
}
