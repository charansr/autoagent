import { createContext, createElement, useContext, useMemo, type ReactNode } from "react";
import type { ApiResult, ChatEvent, ChatStart, Method, Schemas } from "./types";

/** How the UI reaches the API. The extension relays through its service worker (tokens never
 *  touch the listing page); the web app calls fetch directly. */
export interface Transport {
  call<T>(method: Method, path: string, body?: unknown): Promise<ApiResult<T>>;
  /** Streams one copilot turn; returns a cancel function. */
  chat(start: ChatStart, emit: (e: ChatEvent) => void): () => void;
}

const TransportContext = createContext<Transport | null>(null);

export function TransportProvider({ value, children }: { value: Transport; children: ReactNode }) {
  return createElement(TransportContext.Provider, { value }, children);
}

export function useTransport(): Transport {
  const t = useContext(TransportContext);
  if (!t) throw new Error("TransportProvider is missing");
  return t;
}

/** Thin typed wrappers over the transport. No logic here. */
export function createClient({ call }: Pick<Transport, "call">) {
  return {
    onboard: (email: string) => call<Schemas["OnboardResponse"]>("POST", "/api/v1/auth/onboard", { email }),
    me: () => call<Schemas["UserProfile"]>("GET", "/api/v1/auth/me"),
    updateMe: (p: Schemas["ProfileUpdate"]) => call<Schemas["UserProfile"]>("PUT", "/api/v1/auth/me", p),
    analyze: (l: object) => call<Schemas["AnalyzeResponse"]>("POST", "/api/v1/analyze", l),
    listing: (id: string) => call<Schemas["ListingResponse"]>("GET", `/api/v1/listings/${id}`),
    explain: (id: string) => call<Schemas["ExplainResponse"]>("POST", `/api/v1/listings/${id}/explain`),
    quota: () => call<Schemas["QuotaResponse"]>("GET", "/api/v1/quota"),
    saved: (cursor?: string) =>
      call<Schemas["DashboardPage"]>(
        "GET",
        `/api/v1/dashboard/listings?limit=50${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`,
      ),
    save: (id: string) => call<null>("PUT", `/api/v1/listings/${id}/save`),
    unsave: (id: string) => call<null>("DELETE", `/api/v1/listings/${id}/save`),
    draft: (id: string) => call<Schemas["SellerDraft"]>("POST", `/api/v1/seller-draft/${id}`, {}),
    compare: (ids: string[]) => call<Schemas["CompareResponse"]>("POST", "/api/v1/compare", { listing_ids: ids }),
    searches: () => call<Schemas["PreferenceList"]>("GET", "/api/v1/preferences"),
    addSearch: (s: Schemas["PreferenceCreate"]) => call<Schemas["PreferenceResponse"]>("POST", "/api/v1/preferences", s),
    deleteSearch: (id: string) => call<null>("DELETE", `/api/v1/preferences/${id}`),
    alerts: () => call<Schemas["AlertList"]>("GET", "/api/v1/alerts"),
    openAlert: (id: string) => call<null>("POST", `/api/v1/alerts/${id}/opened`),
    feedback: (turnId: string, rating: 1 | -1) =>
      call<null>("POST", "/api/v1/feedback", { copilot_turn_id: turnId, rating }),
  };
}

export function useClient() {
  const transport = useTransport();
  return useMemo(() => createClient(transport), [transport]);
}

export interface Failure {
  kind: "signed_out" | "rate_limited" | "unavailable" | "offline" | "other";
  message: string;
  resetAt?: string;
}

export function toFailure(r: { status: number; error: string; resetAt?: string; signedOut?: boolean }): Failure {
  const kind = r.signedOut
    ? "signed_out"
    : r.status === 429
      ? "rate_limited"
      : r.status === 503
        ? "unavailable"
        : r.status === 0
          ? "offline"
          : "other";
  return { kind, message: r.error, resetAt: r.resetAt };
}
