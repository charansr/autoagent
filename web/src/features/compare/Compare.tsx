import { toFailure, useClient, type Failure } from "@autoagent/shared/client";
import { Button, ErrorState, Skeleton } from "@autoagent/shared/ui/base";
import { useCallback, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useLoad } from "../../lib/useLoad";
import { compareRows } from "./rows";

export function Compare() {
  const [params] = useSearchParams();
  const [a, b] = [params.get("a"), params.get("b")];
  if (!a || !b || a === b) {
    return (
      <p>
        Pick two saved cars to compare.{" "}
        <Link className="font-bold text-signal underline" to="/cars">
          Choose cars
        </Link>
      </p>
    );
  }
  return <Pair key={`${a}:${b}`} a={a} b={b} />;
}

function Pair({ a, b }: { a: string; b: string }) {
  const client = useClient();
  const left = useLoad(useCallback(() => client.listing(a), [client, a]));
  const right = useLoad(useCallback(() => client.listing(b), [client, b]));
  const [narrative, setNarrative] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);

  const broken = left.failure ?? right.failure;
  if (broken) return <ErrorState failure={broken} onRetry={() => (left.retry(), right.retry())} />;
  if (!left.data || !right.data) return <Skeleton label="Loading comparison" />;

  async function recommend() {
    setBusy(true);
    setFailure(null);
    const r = await client.compare([a, b]);
    if (r.ok) setNarrative(r.data.narrative);
    else setFailure(toFailure(r));
    setBusy(false);
  }

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-black">Compare</h1>
      <div className="overflow-x-auto rounded border-2 border-ink bg-paper">
        <table className="w-full min-w-[28rem] text-sm">
          <thead>
            <tr className="border-b-2 border-ink text-left">
              <td className="p-3" />
              {[left.data, right.data].map((l) => (
                <th key={l.id} scope="col" className="p-3 text-base font-extrabold">
                  <Link className="hover:text-signal hover:underline" to={`/cars/${l.id}`}>
                    {l.year} {l.make} {l.model}
                  </Link>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {compareRows(left.data, right.data).map((row) => (
              <tr key={row.label} className="border-t border-line">
                <th scope="row" className="p-3 text-left font-normal text-muted">
                  {row.label}
                </th>
                {row.cells.map((cell, i) => (
                  <td key={i} className={`p-3 tabular-nums ${row.better === i ? "bg-good-soft font-black text-good" : ""}`}>
                    {cell}
                    {row.better === i && <span className="sr-only"> (better)</span>}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {narrative ? (
        <p className="max-w-prose rounded border border-line bg-paper p-4 leading-relaxed">{narrative}</p>
      ) : (
        <Button onClick={() => void recommend()} disabled={busy}>
          {busy ? "Writing…" : "Write a recommendation"}
        </Button>
      )}
      {failure && <ErrorState failure={failure} />}
    </div>
  );
}
