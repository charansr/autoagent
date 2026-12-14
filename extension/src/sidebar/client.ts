import type { components } from "@api-types";
import { api, type ApiResult } from "../messaging";
import type { ScrapedListing } from "../scrapers";

type S = components["schemas"];

// Thin typed wrappers over the service worker's api() proxy. No logic here.
export const client = {
  onboard: (email: string) => api<unknown>("POST", "/api/v1/auth/onboard", { email }),
  me: () => api<S["UserPayload"]>("GET", "/api/v1/auth/me"),
  analyze: (l: ScrapedListing & Partial<Pick<S["ListingPayload"], "user_monthly_miles" | "user_age_bracket">>) =>
    api<S["AnalyzeResponse"]>("POST", "/api/v1/analyze", l),
  listing: (id: string) => api<S["ListingResponse"]>("GET", `/api/v1/listings/${id}`),
  explain: (id: string) => api<S["ExplainResponse"]>("POST", `/api/v1/listings/${id}/explain`),
  quota: () => api<S["QuotaResponse"]>("GET", "/api/v1/quota"),
  save: (id: string) => api<null>("PUT", `/api/v1/listings/${id}/save`),
  draft: (id: string) => api<S["SellerDraft"]>("POST", `/api/v1/seller-draft/${id}`, {}),
  feedback: (turnId: string, rating: 1 | -1) =>
    api<null>("POST", "/api/v1/feedback", { copilot_turn_id: turnId, rating }),
};

export interface Failure {
  kind: "signed_out" | "rate_limited" | "unavailable" | "offline" | "other";
  message: string;
  resetAt?: string;
}

export function toFailure(r: Extract<ApiResult<never>, { ok: false }>): Failure {
  const kind = r.signedOut ? "signed_out" : r.status === 429 ? "rate_limited" : r.status === 503 ? "unavailable" : r.status === 0 ? "offline" : "other";
  return { kind, message: r.error, resetAt: r.resetAt };
}

export function resetTime(iso?: string): string | null {
  const d = iso ? new Date(iso) : null;
  return d && !Number.isNaN(d.getTime()) ? d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : null;
}
