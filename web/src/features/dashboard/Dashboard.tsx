import { money, miles } from "@autoagent/shared/format";
import { band, BAND_TEXT } from "@autoagent/shared/scoreBand";
import { Button, buttonClass, ErrorState, inputClass, Skeleton } from "@autoagent/shared/ui/base";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Alerts } from "../searches/Alerts";
import { SORTS, sortItems, type Item, type SortKey } from "./sort";
import { useSaved } from "./useSaved";

function Score({ label, value }: { label: string; value: number | null }) {
  return (
    <div className="w-16 text-center">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={`rounded py-1 text-xl font-black tabular-nums ${value == null ? "text-muted" : BAND_TEXT[band(value)]}`}>
        {value == null ? "—" : Math.round(value)}
      </dd>
    </div>
  );
}

function Car({ item, grid, selected, onSelect, onRemove }: { item: Item; grid: boolean; selected: boolean; onSelect: () => void; onRemove: () => void }) {
  const name = `${item.year} ${item.make} ${item.model}`;
  return (
    <li
      className={`rounded bg-paper p-4 ${selected ? "border-2 border-signal" : "border border-line"} ${grid ? "flex flex-col gap-3" : "flex flex-col gap-3 sm:flex-row sm:items-center"}`}
    >
      <div className="flex min-w-0 flex-1 items-start gap-3">
        <input type="checkbox" className="mt-1.5 h-4 w-4 accent-signal" checked={selected} onChange={onSelect} aria-label={`Select ${name} to compare`} />
        <div className="min-w-0">
          <h2 className="truncate text-lg font-extrabold">
            <Link className="hover:text-signal hover:underline" to={`/cars/${item.id}`}>
              {name}
            </Link>
          </h2>
          <p className="text-sm text-muted">
            <span className="font-bold text-ink">{money(item.price)}</span>, {miles(item.mileage)},{" "}
            {item.platform === "craigslist" ? "Craigslist" : "Cars.com"}
          </p>
        </div>
      </div>
      <dl className="flex items-end gap-3">
        <Score label="Deal" value={item.deal_score} />
        <Score label="Risk" value={item.risk_score} />
        <div className="min-w-24 text-right">
          <dt className="text-xs text-muted">Monthly</dt>
          <dd className="py-1 text-xl font-black tabular-nums">{item.monthly_cost == null ? "—" : money(item.monthly_cost)}</dd>
        </div>
      </dl>
      <Button variant="quiet" onClick={onRemove} aria-label={`Remove ${name}`}>
        Remove
      </Button>
    </li>
  );
}

export function Dashboard() {
  const { items, failure, remove, retry, more } = useSaved();
  const [sort, setSort] = useState<SortKey>("saved");
  const [grid, setGrid] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  // Keep the two most recent picks; a third replaces the oldest.
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id].slice(-2)));
  const view = (label: string, value: boolean) => (
    <button
      aria-pressed={grid === value}
      onClick={() => setGrid(value)}
      className="px-3 py-1.5 text-sm font-bold first:rounded-l-md last:rounded-r-md aria-pressed:bg-ink aria-pressed:text-white"
    >
      {label}
    </button>
  );

  return (
    <div className="space-y-4">
      <Alerts />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-black">Saved cars</h1>
        {!!items?.length && (
          <div className="flex flex-wrap items-center gap-3">
            {picked.length === 2 && (
              <Link className={buttonClass()} to={`/compare?a=${picked[0]}&b=${picked[1]}`}>
                Compare 2 cars
              </Link>
            )}
            <label className="flex items-center gap-2 whitespace-nowrap text-sm font-bold">
              Sort by
              <select value={sort} onChange={(e) => setSort(e.target.value as SortKey)} className={`w-auto font-normal ${inputClass}`}>
                {Object.entries(SORTS).map(([k, label]) => (
                  <option key={k} value={k}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <div className="flex rounded-md border border-line bg-paper">
              {view("List", false)}
              {view("Grid", true)}
            </div>
          </div>
        )}
      </div>

      {failure && <ErrorState failure={failure} onRetry={retry} />}
      {items === null && !failure && <Skeleton label="Loading saved cars" />}
      {items?.length === 0 && (
        <div className="rounded border-2 border-dashed border-line bg-paper p-8">
          <h2 className="text-lg font-extrabold">No saved cars yet</h2>
          <p className="mt-1 max-w-prose text-muted">
            Open a car listing on Craigslist or Cars.com with the AutoAgent extension installed, then press Save listing.
            It will show up here with its scores.
          </p>
        </div>
      )}
      {!!items?.length && (
        <ul className={grid ? "grid gap-3 md:grid-cols-2 lg:grid-cols-3" : "space-y-3"}>
          {sortItems(items, sort).map((i) => (
            <Car key={i.id} item={i} grid={grid} selected={picked.includes(i.id)} onSelect={() => toggle(i.id)} onRemove={() => void remove(i.id)} />
          ))}
        </ul>
      )}
      {more && (
        <Button variant="secondary" onClick={more}>
          Load more cars
        </Button>
      )}
    </div>
  );
}
