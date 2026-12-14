import type { ReactNode } from "react";
import { resetTime, type Failure } from "./client";
import type { Band } from "./scoreBand";

export const BAND_CLASS: Record<Band, string> = {
  green: "bg-green-100 text-green-800 ring-green-300",
  yellow: "bg-yellow-100 text-yellow-800 ring-yellow-300",
  orange: "bg-orange-100 text-orange-800 ring-orange-300",
  red: "bg-red-100 text-red-800 ring-red-300",
};

export function Skeleton() {
  return (
    <div aria-label="Loading scores" className="animate-pulse space-y-3">
      {[0, 1, 2].map((i) => (
        <div key={i} className="h-16 rounded-lg bg-slate-200" />
      ))}
    </div>
  );
}

export function Button({ children, ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { children: ReactNode }) {
  return (
    <button
      {...p}
      className="rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-50"
    >
      {children}
    </button>
  );
}

const COPY: Record<Failure["kind"], (f: Failure) => string> = {
  signed_out: () => "Sign in from the AutoAgent toolbar icon to analyze this listing.",
  rate_limited: (f) => {
    const t = resetTime(f.resetAt);
    return `You've hit the limit for now.${t ? ` It resets at ${t}.` : " Try again later."}`;
  },
  unavailable: (f) => {
    const t = resetTime(f.resetAt);
    return `AutoAgent's daily AI budget is used up.${t ? ` It resets at ${t}.` : ""} Cached listings still work.`;
  },
  offline: () => "Can't reach the AutoAgent server. Check that it's running, then retry.",
  other: (f) => f.message,
};

export function ErrorState({ failure, onRetry }: { failure: Failure; onRetry?: () => void }) {
  return (
    <div role="alert" className="space-y-2 rounded-lg bg-slate-100 p-3 text-sm text-slate-700">
      <p>{COPY[failure.kind](failure)}</p>
      {onRetry && failure.kind !== "signed_out" && failure.kind !== "rate_limited" && <Button onClick={onRetry}>Retry</Button>}
    </div>
  );
}
