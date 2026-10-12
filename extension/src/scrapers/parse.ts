// Pure text parsers shared by both site scrapers (no DOM, so they are trivially testable).

const MAKES = [
  "Acura", "Alfa Romeo", "Audi", "BMW", "Buick", "Cadillac", "Chevrolet", "Chrysler", "Dodge",
  "Fiat", "Ford", "Genesis", "GMC", "Honda", "Hyundai", "Infiniti", "Jaguar", "Jeep", "Kia",
  "Land Rover", "Lexus", "Lincoln", "Mazda", "Mercedes-Benz", "Mini", "Mitsubishi", "Nissan",
  "Pontiac", "Porsche", "Ram", "Saturn", "Scion", "Subaru", "Tesla", "Toyota", "Volkswagen",
  "Volvo",
].sort((a, b) => b.length - a.length); // longest first so "Land Rover" beats a hypothetical "Land"

export interface Ymm {
  year: number;
  make: string;
  model: string;
}

// Backend tables key on "Camry", "CR-V", "F-150": normalise the poster's casing.
function canonModel(token: string): string {
  if (token !== token.toLowerCase()) return token;
  return /[\d-]/.test(token) ? token.toUpperCase() : token[0]!.toUpperCase() + token.slice(1);
}

/** Pull year/make/model out of free text like "Used 2012 Toyota Camry XLE". */
// ponytail: model = first token after the make (+ a trailing 3-4 digit series like "1500").
// Multi-word models ("Grand Cherokee") lose their second word; add a model list when that bites.
export function parseYmm(text: string): Ymm | null {
  const year = text.match(/\b(19[89]\d|20[0-4]\d)\b/);
  if (!year) return null;
  const after = text.slice(year.index! + 4).trim();
  const make = MAKES.find((m) => after.toLowerCase().startsWith(m.toLowerCase() + " ") || after.toLowerCase() === m.toLowerCase());
  if (!make) return null;
  const [first, second] = after.slice(make.length).trim().split(/\s+/);
  if (!first) return null;
  const model = second && /^\d{3,4}$/.test(second) ? `${canonModel(first)} ${second}` : canonModel(first);
  return { year: Number(year[1]), make, model };
}

export function parseMoney(text: string | null | undefined): number | null {
  const m = text?.match(/\$\s*([\d,]+(?:\.\d+)?)/) ?? text?.match(/^\s*([\d,]+(?:\.\d+)?)\s*$/);
  const n = m ? Number(m[1]!.replace(/,/g, "")) : NaN;
  return Number.isFinite(n) && n > 0 ? n : null;
}

export function parseMiles(text: string | null | undefined): number | null {
  const m = text?.match(/([\d,]+)\s*(?:mi\b|miles\b)?/i);
  const n = m ? Number(m[1]!.replace(/,/g, "")) : NaN;
  return Number.isFinite(n) ? n : null;
}

export const VIN_RE = /\b(?!I)[A-HJ-NPR-Z0-9]{17}\b/;
