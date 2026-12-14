import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { Failure } from "../client";
import { resetTime } from "../format";

const VARIANT = {
  primary: "bg-signal text-white hover:bg-signal-dark",
  secondary: "bg-paper text-ink ring-1 ring-inset ring-line hover:ring-ink",
  quiet: "text-signal hover:bg-signal-soft",
};

export const buttonClass = (variant: keyof typeof VARIANT = "primary") =>
  `inline-flex items-center justify-center rounded-md px-3 py-2 text-sm font-bold transition active:translate-y-px focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-signal disabled:pointer-events-none disabled:opacity-50 ${VARIANT[variant]}`;

export function Button({
  variant,
  className = "",
  ...p
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof VARIANT; children: ReactNode }) {
  return <button {...p} className={`${buttonClass(variant)} ${className}`} />;
}

export const inputClass =
  "w-full rounded-md border border-line bg-paper px-3 py-2 text-sm text-ink placeholder:text-muted focus:border-signal focus:outline-none focus:ring-2 focus:ring-signal/30";

export function Skeleton({ label = "Loading scores" }: { label?: string }) {
  return (
    <div role="status" aria-label={label} className="animate-pulse space-y-3 motion-reduce:animate-none">
      {[0, 1, 2].map((i) => (
        <div key={i} className="h-20 rounded bg-line/60" />
      ))}
    </div>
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
    <div role="alert" className="space-y-2 rounded border border-bad/30 bg-bad-soft p-3 text-sm text-ink">
      <p>{COPY[failure.kind](failure)}</p>
      {onRetry && failure.kind !== "signed_out" && failure.kind !== "rate_limited" && (
        <Button variant="secondary" onClick={onRetry}>
          Retry
        </Button>
      )}
    </div>
  );
}
