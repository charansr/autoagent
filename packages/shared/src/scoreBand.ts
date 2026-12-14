// Higher is better for both Deal and Risk (Risk 100 = lowest risk), so one banding serves both.
export type Band = "green" | "yellow" | "orange" | "red";

export function band(score: number): Band {
  return score >= 75 ? "green" : score >= 55 ? "yellow" : score >= 35 ? "orange" : "red";
}

export const BAND_LABEL = {
  deal: { green: "Great deal", yellow: "Fair price", orange: "Pricey", red: "Overpriced" },
  risk: { green: "Low risk", yellow: "Moderate risk", orange: "High risk", red: "Very high risk" },
} as const;

export const BAND_TEXT: Record<Band, string> = {
  green: "bg-good-soft text-good",
  yellow: "bg-fair-soft text-fair",
  orange: "bg-poor-soft text-poor",
  red: "bg-bad-soft text-bad",
};
