import type { ScrapedListing } from "../src/scrapers";

type Rand = () => number;

/** A pause in ms in [min, max], skewed short with an occasional long one (people mostly skim). */
export function humanDelay(min: number, max: number, rand: Rand = Math.random): number {
  return Math.round(min + (max - min) * rand() ** 1.8);
}

/** Time spent "reading" a listing before moving on. */
export const readTime = (rand: Rand = Math.random) => humanDelay(5_000, 16_000, rand);

/** Every so often a person gets up for a minute. */
export const shouldTakeBreak = (visited: number, rand: Rand = Math.random) => visited > 0 && rand() < 0.12;
export const breakTime = (rand: Rand = Math.random) => humanDelay(30_000, 90_000, rand);

export interface Target {
  make: string;
  model: string;
  year: number;
  /** Listings to collect. At least 5 per exact year/make/model, which is what Deal Score needs. */
  want: number;
}

// 18 popular year/model groups x 6 = 108 listings. Concentrated on purpose: Deal Score needs
// >= 5 comps of the same year, so 100 spread thinly across many years would score nothing.
const g = (make: string, model: string, years: number[]): Target[] => years.map((year) => ({ make, model, year, want: 6 }));
export const TARGETS: Target[] = [
  ...g("Toyota", "Camry", [2012, 2014, 2016]),
  ...g("Honda", "Civic", [2013, 2015, 2017]),
  ...g("Honda", "Accord", [2013, 2015, 2017]),
  ...g("Toyota", "Corolla", [2014, 2016, 2018]),
  ...g("Honda", "CR-V", [2013, 2015, 2017]),
  ...g("Toyota", "RAV4", [2013, 2016]),
  ...g("Ford", "F-150", [2015]),
];

/** Keep only listings that really are the target car at a believable price/mileage (no bait prices). */
export function acceptListing(l: ScrapedListing, t: Pick<Target, "make" | "model" | "year">): boolean {
  return (
    l.year === t.year && l.make === t.make && l.model === t.model &&
    l.price >= 1_500 && l.price <= 150_000 && l.mileage >= 1_000 && l.mileage <= 400_000
  ); // fmt: skip
}
