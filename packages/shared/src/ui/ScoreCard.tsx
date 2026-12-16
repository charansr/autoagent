// The product's signature: a used-car window sticker. Identity on top, the two scores each on a
// banded gauge, then the monthly cost itemised line by line like an options list.
import { money, miles } from "../format";
import { band, BAND_LABEL, BAND_TEXT } from "../scoreBand";
import type { Schemas } from "../types";

type Listing = Schemas["ListingResponse"];

interface Components {
  deal?: { low_confidence?: boolean };
  risk?: { excluded?: string[] };
  cost?: Partial<Record<(typeof COST_LINES)[number][0], number>>;
  inputs?: { vin_decoded?: boolean; comp_count?: number; nhtsa_available?: boolean };
}

const COST_LINES = [
  ["loan_payment", "Loan payment"],
  ["fuel_cost", "Fuel"],
  ["insurance_monthly", "Insurance"],
  ["maintenance_monthly", "Maintenance"],
  ["depreciation_monthly", "Value lost"],
] as const;

/** 0-100 track split at the band boundaries, with a marker at the score. */
function Gauge({ score }: { score: number }) {
  return (
    <div aria-hidden="true" className="relative mt-2 pb-2">
      <div className="flex h-2 gap-px">
        <span className="basis-[35%] rounded-l-full bg-bad/70" />
        <span className="basis-[20%] bg-poor/70" />
        <span className="basis-[20%] bg-fair/60" />
        <span className="basis-[25%] rounded-r-full bg-good/70" />
      </div>
      <span
        className="absolute top-2 -translate-x-1/2 border-x-[6px] border-b-[8px] border-x-transparent border-b-ink"
        style={{ left: `${Math.min(98, Math.max(2, score))}%` }}
      />
    </div>
  );
}

function ScoreRow({ name, note, score, label, flag }: { name: string; note: string; score: number | null | undefined; label?: string; flag?: string }) {
  return (
    <div className="border-t border-line px-4 py-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-sm font-bold">{name}</h3>
          <p className="text-xs text-muted">{note}</p>
          <p className="mt-1.5 flex flex-wrap items-center gap-1.5">
            {score == null ? (
              <span className="text-xs text-muted">insufficient data</span>
            ) : (
              <span className={`rounded px-1.5 py-0.5 text-xs font-bold ${BAND_TEXT[band(score)]}`}>{label}</span>
            )}
            {score != null && flag && <span className="text-xs text-muted">{flag}</span>}
          </p>
        </div>
        <span className="text-5xl font-black leading-none tracking-tight tabular-nums">
          {score == null ? "—" : Math.round(score)}
        </span>
      </div>
      {score != null && <Gauge score={score} />}
    </div>
  );
}

export function ScoreCard({ listing }: { listing: Listing }) {
  const s = listing.scores;
  const comp = listing.score_components as Components | null;
  const noVin = comp?.inputs?.vin_decoded === false;
  const noRecords = comp?.inputs?.nhtsa_available === false;
  const riskExcluded = comp?.risk?.excluded?.length ?? 0;
  const deal = s?.deal_score;
  const risk = s?.risk_score;
  const cost = s?.monthly_cost;

  return (
    <section aria-label="Scorecard" className="rounded border-2 border-ink bg-paper text-ink">
      <header className="px-4 py-3">
        <h2 className="text-base font-extrabold leading-snug">
          {listing.year} {listing.make} {listing.model}
        </h2>
        <p className="text-sm text-muted">
          <span className="font-bold text-ink">{money(listing.price)}</span> asking, {miles(listing.mileage)}
        </p>
      </header>
      <ScoreRow
        name="Deal score"
        note="higher = better price"
        score={deal}
        label={deal == null ? undefined : BAND_LABEL.deal[band(deal)]}
        flag={comp?.deal?.low_confidence ? "low confidence" : undefined}
      />
      <ScoreRow
        name="Risk score"
        note="higher = safer (100 is lowest risk)"
        score={risk}
        label={risk == null ? undefined : BAND_LABEL.risk[band(risk)]}
        flag={noRecords ? "incomplete" : noVin || riskExcluded ? "estimated" : undefined}
      />
      <div className="border-t-2 border-ink px-4 py-3">
        <div className="flex items-baseline justify-between gap-3">
          <h3 className="text-sm font-bold">True monthly cost</h3>
          <span className="text-2xl font-black tabular-nums">{cost == null ? "—" : `${money(cost)}/mo`}</span>
        </div>
        {comp?.cost && (
          <dl className="mt-2 space-y-1 text-xs text-muted">
            {COST_LINES.map(([key, name]) =>
              comp.cost![key] == null ? null : (
                <div key={key} className="flex items-baseline gap-2">
                  <dt>{name}</dt>
                  <span className="flex-1 border-b border-dotted border-line" />
                  <dd className="tabular-nums text-ink">{money(comp.cost![key]!)}</dd>
                </div>
              ),
            )}
          </dl>
        )}
      </div>
      {noRecords && (
        <p className="border-t border-line bg-poor-soft px-4 py-2 text-xs">
          Federal safety records couldn't be reached, so the risk score leaves some of them out. Check again later.
        </p>
      )}
      {noVin && (
        <p className="border-t border-line px-4 py-2 text-xs text-muted">
          Estimated (no VIN): recall history couldn't be checked for this exact car.
        </p>
      )}
    </section>
  );
}
