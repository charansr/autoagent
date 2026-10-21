import type { ScrapedListing } from "../src/scrapers";
import { describe, expect, it } from "vitest";
import { acceptListing, TARGETS, humanDelay, readTime, shouldTakeBreak } from "../scripts/pacing";

describe("humanDelay", () => {
  it("stays inside [min, max] for any random draw", () => {
    for (const r of [0, 0.001, 0.5, 0.999, 1]) {
      const d = humanDelay(5_000, 14_000, () => r);
      expect(d).toBeGreaterThanOrEqual(5_000);
      expect(d).toBeLessThanOrEqual(14_000);
    }
  });
  it("is skewed short: most pauses are below the midpoint, a few run long", () => {
    const draws = Array.from({ length: 1000 }, (_, i) => humanDelay(0, 1000, () => i / 999));
    expect(draws.filter((d) => d < 500).length).toBeGreaterThan(600);
  });
  it("reading a page takes seconds, not milliseconds", () => {
    expect(readTime(() => 0)).toBeGreaterThanOrEqual(5_000);
  });
});

describe("breaks", () => {
  it("takes a longer break every so often, never on page 0", () => {
    expect(shouldTakeBreak(0, () => 0)).toBe(false);
    const hits = [...Array(200).keys()].filter((i) => shouldTakeBreak(i, (() => { let s = i; return () => ((s = (s * 9301 + 49297) % 233280) / 233280); })())).length;
    expect(hits).toBeGreaterThan(5);
    expect(hits).toBeLessThan(60);
  });
});

describe("acceptListing", () => {
  const ok: ScrapedListing = { url: "u", platform: "craigslist", title: "t", price: 9000, year: 2014, make: "Toyota", model: "Camry", mileage: 90000, description: "d", days_on_market: 1 };
  const target = { make: "Toyota", model: "Camry", year: 2014 };
  it("accepts a matching, sane listing", () => expect(acceptListing(ok, target)).toBe(true));
  it("ignores model casing (the scraper upper-cases tokens like 4RUNNER)", () => expect(acceptListing({ ...ok, model: "4RUNNER" }, { ...target, model: "4Runner" })).toBe(true));
  it.each<[ScrapedListing, string]>([
    [{ ...ok, year: 2013 }, "wrong year"],
    [{ ...ok, model: "Corolla" }, "wrong model"],
    [{ ...ok, price: 500 }, "bait price"],
    [{ ...ok, price: 400_000 }, "absurd price"],
    [{ ...ok, mileage: 0 }, "zero miles"],
    [{ ...ok, mileage: 900_000 }, "absurd miles"],
  ])("rejects %#: %s", (l) => expect(acceptListing(l, target)).toBe(false));
});

describe("targets", () => {
  it("plans many listings in groups of >= 5 comps each", () => {
    const total = TARGETS.reduce((n, t) => n + t.want, 0);
    expect(total).toBeGreaterThanOrEqual(300);
    expect(TARGETS.every((t) => t.want >= 5)).toBe(true);
    expect(new Set(TARGETS.map((t) => `${t.make}${t.model}${t.year}`)).size).toBe(TARGETS.length);
  });
});
