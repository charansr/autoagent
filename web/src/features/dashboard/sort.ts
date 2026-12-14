import type { Schemas } from "@autoagent/shared/types";

export type Item = Schemas["DashboardItem"];

export const SORTS = {
  saved: "Recently saved",
  deal: "Best deal",
  risk: "Lowest risk",
  monthly: "Lowest monthly cost",
  price: "Lowest price",
} as const;
export type SortKey = keyof typeof SORTS;

// Each key as "bigger comes first"; null (not scored) sorts after everything.
const RANK: Record<SortKey, (i: Item) => number | null> = {
  saved: (i) => Date.parse(i.saved_at),
  deal: (i) => i.deal_score,
  risk: (i) => i.risk_score, // 100 = lowest risk
  monthly: (i) => (i.monthly_cost == null ? null : -i.monthly_cost),
  price: (i) => -i.price,
};

export function sortItems(items: readonly Item[], key: SortKey): Item[] {
  const rank = (i: Item) => RANK[key](i) ?? -Infinity;
  return [...items].sort((a, b) => (rank(a) === rank(b) ? 0 : rank(a) > rank(b) ? -1 : 1));
}
