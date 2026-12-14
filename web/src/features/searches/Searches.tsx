import { toFailure, useClient, type Failure } from "@autoagent/shared/client";
import { money, miles } from "@autoagent/shared/format";
import type { Schemas } from "@autoagent/shared/types";
import { Button, ErrorState, inputClass, Skeleton } from "@autoagent/shared/ui/base";
import { useCallback, useState, type FormEvent, type InputHTMLAttributes } from "react";
import { useLoad } from "../../lib/useLoad";

type Search = Schemas["PreferenceResponse"];

function summary(s: Search) {
  const years = s.year_min && s.year_max ? `${s.year_min} to ${s.year_max}` : s.year_min ? `${s.year_min} or newer` : s.year_max ? `${s.year_max} or older` : null;
  return [
    years,
    s.price_max && `up to ${money(s.price_max)}`,
    s.mileage_max && `under ${miles(s.mileage_max)}`,
    `within ${s.radius_miles} mi of ${s.zip_code}`,
    s.min_deal_score != null && `deal score ${s.min_deal_score}+`,
    s.min_risk_score != null && `risk score ${s.min_risk_score}+`,
  ]
    .filter(Boolean)
    .join(", ");
}

function Field({ label, ...props }: InputHTMLAttributes<HTMLInputElement> & { label: string }) {
  return (
    <label className="block text-sm font-bold">
      {label}
      <input {...props} className={`mt-1 font-normal ${inputClass}`} />
    </label>
  );
}

export function Searches() {
  const client = useClient();
  const { data, failure, retry } = useLoad(useCallback(() => client.searches(), [client]));
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Failure | null>(null);

  async function add(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    const text = (name: string) => String(f.get(name) ?? "").trim();
    const num = (name: string) => (text(name) ? Number(text(name)) : null);
    setBusy(true);
    setProblem(null);
    const r = await client.addSearch({
      make: text("make"),
      model: text("model"),
      year_min: num("year_min"),
      year_max: num("year_max"),
      price_max: num("price_max"),
      mileage_max: num("mileage_max"),
      radius_miles: num("radius_miles") ?? 50,
      min_deal_score: num("min_deal_score"),
      min_risk_score: num("min_risk_score"),
      craigslist_site: text("craigslist_site").toLowerCase() || null,
      notify_email: f.has("notify_email"),
    });
    setBusy(false);
    if (!r.ok) return setProblem(toFailure(r));
    form.reset();
    retry();
  }

  async function remove(id: string) {
    const r = await client.deleteSearch(id);
    if (r.ok) retry();
    else setProblem(toFailure(r));
  }

  return (
    <div className="grid items-start gap-6 md:grid-cols-[1fr_20rem]">
      <section className="space-y-3">
        <h1 className="text-2xl font-black">Searches</h1>
        <p className="max-w-prose text-sm text-muted">
          AutoAgent checks for new listings every few hours, scores them, and tells you about the ones that pass.
        </p>
        {failure && <ErrorState failure={failure} onRetry={retry} />}
        {!data && !failure && <Skeleton label="Loading searches" />}
        {data?.items.length === 0 && <p className="rounded border-2 border-dashed border-line bg-paper p-6 text-muted">No searches yet. Add the car you are looking for.</p>}
        <ul className="space-y-3">
          {data?.items.map((s) => (
            <li key={s.id} className="flex items-start justify-between gap-3 rounded border border-line bg-paper p-4">
              <div>
                <h2 className="text-lg font-extrabold">{`${s.make} ${s.model}`}</h2>
                <p className="text-sm">{summary(s)}</p>
                <p className="text-sm text-muted">{s.craigslist_site ? `Craigslist (${s.craigslist_site}) and Cars.com` : "Cars.com only"}</p>
              </div>
              <Button variant="quiet" onClick={() => void remove(s.id)} aria-label={`Delete ${s.make} ${s.model} search`}>
                Delete
              </Button>
            </li>
          ))}
        </ul>
      </section>

      <form onSubmit={(e) => void add(e)} className="grid grid-cols-2 gap-3 rounded border border-line bg-paper p-4">
        <h2 className="col-span-2 text-lg font-extrabold">Add a search</h2>
        <Field label="Make" name="make" required maxLength={40} />
        <Field label="Model" name="model" required maxLength={40} />
        <Field label="Oldest year" name="year_min" type="number" min={1900} max={2100} />
        <Field label="Newest year" name="year_max" type="number" min={1900} max={2100} />
        <Field label="Highest price" name="price_max" type="number" min={1} />
        <Field label="Most miles" name="mileage_max" type="number" min={1} />
        <Field label="Lowest deal score" name="min_deal_score" type="number" min={0} max={100} />
        <Field label="Lowest risk score" name="min_risk_score" type="number" min={0} max={100} />
        <Field label="Radius in miles" name="radius_miles" type="number" min={5} max={500} defaultValue={50} />
        <Field label="Craigslist site" name="craigslist_site" pattern="[A-Za-z]{2,30}" placeholder="sfbay" />
        <p className="col-span-2 text-xs text-muted">
          The Craigslist site is the first part of your local address, like sfbay in sfbay.craigslist.org. Leave it empty to search Cars.com only.
        </p>
        <label className="col-span-2 flex items-center gap-2 text-sm font-bold">
          <input type="checkbox" name="notify_email" defaultChecked className="h-4 w-4 accent-signal" />
          Email me new matches
        </label>
        {problem && (
          <div className="col-span-2">
            <ErrorState failure={problem} />
          </div>
        )}
        <Button type="submit" disabled={busy} className="col-span-2">
          Save search
        </Button>
      </form>
    </div>
  );
}
