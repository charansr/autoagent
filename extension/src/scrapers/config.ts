// Per-site selectors live here so a site redesign is a config edit, not a code change.
// Verified against real pages in Oct 2026; the PRD §15.1 guesses were wrong for Cars.com
// (no h1.listing-title / .primary-price / data-qa hooks) and weak for Craigslist mileage.

export interface SiteConfig {
  platform: "craigslist" | "cars_com";
  title: string;
  price: string;
  /** Element whose text holds the odometer reading. */
  mileage: string;
  description: string;
  /** Optional structured year+make+model text (Craigslist posters fill this in a form). */
  ymm?: string;
  /** ISO timestamp attribute used for days-on-market. */
  postedAt?: string;
  /** Labels (dt text) whose dd values are appended to the description as facts. */
  dtFacts?: string[];
  /** Elements whose text is appended as facts ("odometer: 122,000"). */
  attrFacts?: string;
  /** Text inside the description element to drop (print-only QR block etc.). */
  strip?: string;
}

export const CRAIGSLIST: SiteConfig = {
  platform: "craigslist",
  title: "#titletextonly",
  price: ".postingtitletext .price",
  mileage: ".attr.auto_miles .valu",
  description: "#postingbody",
  ymm: ".attrgroup",
  postedAt: "time.timeago",
  attrFacts: ".attrgroup .attr:not(.important)",
  strip: ".print-information",
};

export const CARS_COM: SiteConfig = {
  platform: "cars_com",
  title: "h1",
  price: ".price-mileage-row .price",
  mileage: ".price-mileage-row .mileage",
  description: "cars-line-clamp",
  dtFacts: ["Accidents", "Owner", "Title"],
};
