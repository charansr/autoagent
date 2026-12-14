import { money, miles } from "@autoagent/shared/format";
import type { Schemas } from "@autoagent/shared/types";

type Listing = Schemas["ListingResponse"];

export interface Row {
  label: string;
  cells: [string, string];
  better: 0 | 1 | null;
}

const COST_LINES = [
  ["loan_payment", "Loan payment"],
  ["fuel_cost", "Fuel"],
  ["insurance_monthly", "Insurance"],
  ["maintenance_monthly", "Maintenance"],
  ["depreciation_monthly", "Value lost"],
] as const;

export function compareRows(a: Listing, b: Listing): Row[] {
  const row = (label: string, pick: (l: Listing) => number | null | undefined, show: (n: number) => string, higherWins: boolean): Row => {
    const [x, y] = [pick(a) ?? null, pick(b) ?? null];
    const better = x === null || y === null || x === y ? null : x > y === higherWins ? 0 : 1;
    return { label, cells: [x === null ? "Not available" : show(x), y === null ? "Not available" : show(y)], better };
  };
  const whole = (n: number) => String(Math.round(n));
  const cost = (l: Listing) => (l.score_components as { cost?: Record<string, number> } | null)?.cost;
  return [
    row("Asking price", (l) => l.price, money, false),
    row("Mileage", (l) => l.mileage, miles, false),
    row("Deal score", (l) => l.scores?.deal_score, whole, true),
    row("Risk score (higher is safer)", (l) => l.scores?.risk_score, whole, true),
    row("Monthly cost", (l) => l.scores?.monthly_cost, money, false),
    ...COST_LINES.map(([key, label]) => row(label, (l) => cost(l)?.[key], money, false)),
  ];
}
