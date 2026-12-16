import { useCallback, useEffect, useState } from "react";
import { send, type AuthState } from "../messaging";
import { toFailure, useClient, type Failure } from "@autoagent/shared/client";
import type { Schemas as S } from "@autoagent/shared/types";
import { type ScrapeResult } from "../scrapers";

export type AnalysisState =
  | { status: "loading" }
  | { status: "unreadable"; reason: string }
  | { status: "error"; failure: Failure }
  | { status: "ready"; listing: S["ListingResponse"]; quota: S["QuotaResponse"] | null };

/** Scrape result -> /analyze -> full listing (components + cached explanation) + quota. */
export function useAnalysis(scrape: ScrapeResult) {
  const client = useClient();
  const [state, setState] = useState<AnalysisState>(
    scrape.ok ? { status: "loading" } : { status: "unreadable", reason: scrape.reason },
  );

  const run = useCallback(async () => {
    if (!scrape.ok) return;
    // Profile is best-effort: a user who hasn't onboarded gets backend defaults.
    let me = await client.me();
    if (!me.ok && me.status === 404) {
      // First use: the copilot/save tables have a foreign key to users, so create the (bare)
      // profile row now. The web app's onboarding can fill zip/mileage in later.
      const { email } = await send<AuthState>({ type: "auth_state" });
      if (email) {
        await client.onboard(email);
        me = await client.me();
      }
    }
    const profile = me.ok
      ? { user_monthly_miles: me.data.monthly_mileage_est ?? undefined, user_age_bracket: me.data.age_bracket }
      : {};
    const analyzed = await client.analyze({ ...scrape.listing, ...profile });
    if (!analyzed.ok) return setState({ status: "error", failure: toFailure(analyzed) });
    const [full, quota] = await Promise.all([client.listing(analyzed.data.listing_id), client.quota()]);
    if (!full.ok) return setState({ status: "error", failure: toFailure(full) });
    setState({ status: "ready", listing: full.data, quota: quota.ok ? quota.data : null });
  }, [client, scrape]);

  const load = useCallback(async () => {
    try {
      await run();
    } catch (e) {
      // A closed worker channel / invalidated extension context rejects send(): don't spin forever.
      setState({ status: "error", failure: { kind: "offline", message: e instanceof Error ? e.message : String(e) } });
    }
  }, [run]);

  // The initial state is already "loading", so only an explicit retry needs to set it.
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- fetch-on-mount; setState only runs after awaits
    void load();
  }, [load]);
  const retry = useCallback(() => {
    setState({ status: "loading" });
    void load();
  }, [load]);
  return { state, retry };
}
