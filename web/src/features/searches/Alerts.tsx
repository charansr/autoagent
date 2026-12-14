import { useClient } from "@autoagent/shared/client";
import { money } from "@autoagent/shared/format";
import { useCallback } from "react";
import { Link } from "react-router-dom";
import { useLoad } from "../../lib/useLoad";

/** Matches from saved searches that haven't been opened yet. Extra, not essential: any failure
 *  shows nothing rather than an error above the user's saved cars. */
export function Alerts() {
  const client = useClient();
  const { data } = useLoad(useCallback(() => client.alerts(), [client]));
  const fresh = data?.items.filter((a) => !a.opened_at) ?? [];
  if (!fresh.length) return null;
  return (
    <section className="rounded border-2 border-signal bg-signal-soft p-4">
      <h2 className="font-extrabold">New matches from your searches</h2>
      <ul className="mt-2 divide-y divide-signal/20">
        {fresh.map((a) => (
          <li key={a.id} className="flex flex-wrap items-baseline justify-between gap-x-4 py-2 text-sm">
            <Link className="font-bold text-signal hover:underline" to={`/cars/${a.listing_id}`} onClick={() => void client.openAlert(a.id)}>
              {a.title}
            </Link>
            <span className="tabular-nums">
              {money(a.price)}
              {a.deal_score != null && `, deal ${Math.round(a.deal_score)}`}
              {a.risk_score != null && `, risk ${Math.round(a.risk_score)}`}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
