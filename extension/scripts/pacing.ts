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

// Deal Score matches the same model within +-2 model years, so anchors every 5 years (2008, 2013,
// 2018) cover 2006-2020 per model with ~5 listings each. The first 18 groups below were collected
// earlier; rerunning skips any group already complete (the output file is resumable).
const g = (make: string, model: string, years: number[], want = 5): Target[] => years.map((year) => ({ make, model, year, want }));
const ANCHORS = [2008, 2013, 2018];
const OLD: Array<[string, string]> = [["Toyota", "Camry"], ["Honda", "Civic"], ["Honda", "Accord"], ["Toyota", "Corolla"], ["Honda", "CR-V"], ["Toyota", "RAV4"], ["Ford", "F-150"]];
const NEW: Array<[string, string]> = [
  ["Toyota", "4Runner"], ["Toyota", "Tacoma"], ["Toyota", "Highlander"], ["Toyota", "Prius"],
  ["Honda", "Odyssey"], ["Honda", "Pilot"], ["Ford", "Escape"], ["Ford", "Focus"], ["Ford", "Mustang"],
  ["Chevrolet", "Silverado 1500"], ["Chevrolet", "Malibu"], ["Chevrolet", "Equinox"],
  ["Nissan", "Altima"], ["Nissan", "Sentra"], ["Nissan", "Rogue"], ["Jeep", "Wrangler"],
  ["Subaru", "Outback"], ["Subaru", "Forester"], ["Hyundai", "Elantra"], ["Hyundai", "Sonata"],
];
export const TARGETS: Target[] = [
  // earlier collection: concentrated 2012-2018 groups, 6 each
  ...g("Toyota", "Camry", [2012, 2014, 2016], 6), ...g("Honda", "Civic", [2013, 2015, 2017], 6),
  ...g("Honda", "Accord", [2013, 2015, 2017], 6), ...g("Toyota", "Corolla", [2014, 2016, 2018], 6),
  ...g("Honda", "CR-V", [2013, 2015, 2017], 6), ...g("Toyota", "RAV4", [2013, 2016], 6),
  ...g("Ford", "F-150", [2015], 6),
  // new: wide coverage so +-2 year matching finds comps for any common model/year
  ...OLD.flatMap(([mk, md]) => g(mk, md, [2008, 2020])),
  ...NEW.flatMap(([mk, md]) => g(mk, md, ANCHORS)),
];

/** Keep only listings that really are the target car at a believable price/mileage (no bait prices). */
export function acceptListing(l: ScrapedListing, t: Pick<Target, "make" | "model" | "year">): boolean {
  return (
    l.year === t.year && l.make === t.make && l.model.toLowerCase() === t.model.toLowerCase() &&
    l.price >= 1_500 && l.price <= 150_000 && l.mileage >= 1_000 && l.mileage <= 400_000
  ); // fmt: skip
}
