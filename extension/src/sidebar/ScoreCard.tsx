import type { components } from "@api-types";
import { band, BAND_LABEL } from "./scoreBand";
import { BAND_CLASS } from "./ui";

type Listing = components["schemas"]["ListingResponse"];

function Tile({ name, note, value, hint, cls }: { name: string; note?: string; value: string; hint?: string; cls: string }) {
  return (
    <div className={`rounded-lg p-3 ring-1 ${cls}`}>
      <div className="text-xs font-medium uppercase tracking-wide opacity-80">{name}</div>
      {note && <div className="text-[10px] opacity-70">{note}</div>}
      <div className="text-2xl font-bold">{value}</div>
      {hint && <div className="text-xs">{hint}</div>}
    </div>
  );
}

const NEUTRAL = "bg-slate-100 text-slate-800 ring-slate-300";

export function ScoreCard({ listing }: { listing: Listing }) {
  const s = listing.scores;
  const comp = listing.score_components as {
    deal?: { low_confidence?: boolean };
    risk?: { excluded?: string[] };
    inputs?: { vin_decoded?: boolean; comp_count?: number };
  } | null;
  const noVin = comp?.inputs?.vin_decoded === false;
  const riskExcluded = comp?.risk?.excluded?.length ?? 0;

  const deal = s?.deal_score;
  const risk = s?.risk_score;
  const cost = s?.monthly_cost;
  return (
    <section aria-label="Scorecard" className="space-y-2">
      <div className="grid grid-cols-2 gap-2">
        <Tile
          name="Deal score" note="higher = better price"
          value={deal == null ? "—" : String(Math.round(deal))}
          hint={deal == null ? "insufficient data" : comp?.deal?.low_confidence ? `${BAND_LABEL.deal[band(deal)]} · low confidence` : BAND_LABEL.deal[band(deal)]}
          cls={deal == null ? NEUTRAL : BAND_CLASS[band(deal)]}
        />
        <Tile
          name="Risk score" note="higher = safer (100 is lowest risk)"
          value={risk == null ? "—" : String(Math.round(risk))}
          hint={risk == null ? "insufficient data" : `${BAND_LABEL.risk[band(risk)]}${noVin || riskExcluded ? " · estimated" : ""}`}
          cls={risk == null ? NEUTRAL : BAND_CLASS[band(risk)]}
        />
      </div>
      <Tile name="True monthly cost" value={cost == null ? "—" : `$${Math.round(cost).toLocaleString()}/mo`} cls={NEUTRAL} />
      {noVin && <p className="text-xs text-slate-500">Estimated (no VIN): recall history couldn't be checked.</p>}
    </section>
  );
}
