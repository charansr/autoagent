import type { components } from "@api-types";
import { CARS_COM, CRAIGSLIST, type SiteConfig } from "./config";
import { parseMiles, parseMoney, parseYmm, VIN_RE } from "./parse";

export type ScrapedListing = Pick<
  components["schemas"]["ListingPayload"],
  "url" | "platform" | "title" | "price" | "year" | "make" | "model" | "mileage" | "description" | "days_on_market"
>;
export type ScrapeResult = { ok: true; listing: ScrapedListing } | { ok: false; reason: string };

const CONFIGS: Record<string, SiteConfig> = { craigslist: CRAIGSLIST, cars_com: CARS_COM };

export function platformFor(url: URL): "craigslist" | "cars_com" | null {
  if (url.hostname.endsWith("craigslist.org") && /\/d\//.test(url.pathname)) return "craigslist";
  if (url.hostname === "www.cars.com" && url.pathname.startsWith("/vehicledetail/")) return "cars_com";
  return null;
}

const text = (doc: Document, sel: string) => doc.querySelector(sel)?.textContent?.replace(/\s+/g, " ").trim() ?? "";

function descriptionOf(doc: Document, cfg: SiteConfig): string {
  const el = doc.querySelector(cfg.description)?.cloneNode(true) as Element | undefined;
  if (cfg.strip) el?.querySelectorAll(cfg.strip).forEach((n) => n.remove());
  return el?.textContent?.replace(/\s+/g, " ").trim() ?? "";
}

// Facts that live outside the description (VIN, owners, accidents) are appended to it, because
// the backend's LLM extraction only reads description text.
function factsOf(doc: Document, cfg: SiteConfig): string[] {
  const facts: string[] = [];
  const vin = (doc.body.textContent ?? "").match(new RegExp(`VIN:\\s*(${VIN_RE.source})`));
  if (vin) facts.push(`VIN: ${vin[1]}`);
  for (const label of cfg.dtFacts ?? []) {
    const dt = [...doc.querySelectorAll("dt")].find((e) => e.textContent?.trim() === label);
    const value = dt?.nextElementSibling?.textContent?.trim();
    if (value) facts.push(`${label}: ${value}`);
  }
  if (cfg.attrFacts) {
    doc.querySelectorAll(cfg.attrFacts).forEach((e) => {
      const t = e.textContent?.replace(/\s+/g, " ").trim();
      if (t && !t.startsWith("VIN:")) facts.push(t);
    });
  }
  return facts;
}

function daysSince(iso: string | null | undefined): number {
  const t = iso ? Date.parse(iso) : NaN;
  return Number.isFinite(t) ? Math.max(0, Math.floor((Date.now() - t) / 86_400_000)) : 0;
}

export function scrapeListing(doc: Document, pageUrl: URL): ScrapeResult {
  const platform = platformFor(pageUrl);
  if (!platform) return { ok: false, reason: "not a listing page" };
  const cfg = CONFIGS[platform]!;

  const title = text(doc, cfg.title);
  const price = parseMoney(text(doc, cfg.price));
  if (price === null) return { ok: false, reason: "price not found" };
  const mileage = parseMiles(text(doc, cfg.mileage));
  if (mileage === null) return { ok: false, reason: "mileage not found" };
  // Structured YMM first (more reliable than a free-text title), then the title.
  const ymm = (cfg.ymm && parseYmm(text(doc, cfg.ymm))) || parseYmm(title);
  if (!ymm) return { ok: false, reason: "year/make/model not found" };

  const body = descriptionOf(doc, cfg);
  const description = [body, ...factsOf(doc, cfg)].filter(Boolean).join("\n");
  const posted = cfg.postedAt ? doc.querySelector(cfg.postedAt)?.getAttribute("datetime") : null;

  return {
    ok: true,
    listing: {
      url: pageUrl.origin + pageUrl.pathname, // drop query/hash so the backend's URL cache key is stable
      platform,
      title,
      price,
      mileage,
      ...ymm,
      description,
      days_on_market: daysSince(posted),
    },
  };
}
