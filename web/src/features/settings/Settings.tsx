import { useClient } from "@autoagent/shared/client";
import { money } from "@autoagent/shared/format";
import { ErrorState, Skeleton } from "@autoagent/shared/ui/base";
import { useCallback, useState } from "react";
import { useLoad } from "../../lib/useLoad";
import { ProfileForm } from "./ProfileForm";

export function Settings() {
  const client = useClient();
  const me = useLoad(useCallback(() => client.me(), [client]));
  const quota = useLoad(useCallback(() => client.quota(), [client]));
  const [saved, setSaved] = useState(false);

  return (
    <div className="grid gap-6 md:grid-cols-2">
      <section className="space-y-3">
        <h1 className="text-2xl font-black">Settings</h1>
        {me.failure && <ErrorState failure={me.failure} onRetry={me.retry} />}
        {!me.data && !me.failure && <Skeleton label="Loading profile" />}
        {me.data && (
          <>
            <p className="text-sm text-muted">Signed in as {me.data.email}</p>
            <ProfileForm initial={me.data} submitLabel="Save profile" onSaved={() => setSaved(true)} />
            <p aria-live="polite" className="text-sm font-bold text-good">
              {saved && "Profile saved"}
            </p>
          </>
        )}
      </section>
      <section className="space-y-3">
        <h2 className="text-lg font-extrabold">Today's limits</h2>
        {quota.failure && <ErrorState failure={quota.failure} onRetry={quota.retry} />}
        {quota.data && (
          <dl className="divide-y divide-line rounded border border-line bg-paper text-sm">
            <div className="flex justify-between gap-4 p-3">
              <dt>Analyses left this hour</dt>
              <dd className="font-bold tabular-nums">
                {quota.data.analyze_remaining} of {quota.data.analyze_limit}
              </dd>
            </div>
            {quota.data.daily.map((q) => (
              <div key={q.name} className="flex justify-between gap-4 p-3">
                <dt>{q.name}</dt>
                <dd className="font-bold tabular-nums">
                  {q.used} of {q.limit} used
                </dd>
              </div>
            ))}
            <div className="flex justify-between gap-4 p-3">
              <dt>AI budget used today (shared by everyone)</dt>
              <dd className="font-bold tabular-nums">
                {money(quota.data.spend_today_usd)} of {money(quota.data.daily_budget_usd)}
              </dd>
            </div>
          </dl>
        )}
      </section>
    </div>
  );
}
