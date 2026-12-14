export const money = (n: number) => `$${Math.round(n).toLocaleString("en-US")}`;
export const miles = (n: number) => `${n.toLocaleString("en-US")} miles`;

export function resetTime(iso?: string): string | null {
  const d = iso ? new Date(iso) : null;
  return d && !Number.isNaN(d.getTime()) ? d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : null;
}
