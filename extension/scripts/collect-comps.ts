// Collects real asking prices from Craigslist into data/comps_craigslist.jsonl, reusing the
// extension's own scraper (src/scrapers). Run: `npm run collect-comps` (headed Chromium).
//
// Pacing is deliberately slow and human-like: seconds of "reading" per listing, scrolling,
// longer breaks now and then, shuffled order. It stops at the first sign of a block rather than
// pushing through. It is resumable: URLs already in the output file are skipped.
import { chromium, type Page } from "@playwright/test";
import { appendFileSync, existsSync, readFileSync } from "node:fs";
import { JSDOM } from "jsdom";
import { scrapeListing } from "../src/scrapers";
import { acceptListing, breakTime, humanDelay, readTime, shouldTakeBreak, TARGETS, type Target } from "./pacing";

const OUT = "../data/comps_craigslist.jsonl";
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const log = (m: string) => console.log(`${new Date().toISOString().slice(11, 19)} ${m}`);

const BLOCK = /blocked|captcha|unusual traffic|too many requests|access denied|attention required/i;

class Blocked extends Error {}
async function visit(page: Page, url: string) {
  const resp = await page.goto(url, { waitUntil: "domcontentloaded" });
  const status = resp?.status() ?? 0;
  const title = await page.title();
  if (status === 403 || status === 429 || BLOCK.test(title)) throw new Blocked(`${status} "${title}" at ${url}`);
}

async function skim(page: Page) {
  for (let i = 0; i < 1 + Math.floor(Math.random() * 3); i++) {
    await page.mouse.wheel(0, 200 + Math.random() * 500);
    await sleep(humanDelay(400, 1600));
  }
}

const seen = new Set<string>();
const counts = new Map<string, number>();
const key = (t: Pick<Target, "make" | "model" | "year">) => `${t.year} ${t.make} ${t.model}`;
if (existsSync(OUT)) {
  for (const line of readFileSync(OUT, "utf8").split("\n").filter(Boolean)) {
    const l = JSON.parse(line);
    seen.add(l.url);
    counts.set(key(l), (counts.get(key(l)) ?? 0) + 1);
  }
  log(`resuming: ${seen.size} listings already collected`);
}

const shuffled = [...TARGETS].sort(() => Math.random() - 0.5);
const browser = await chromium.launch({ channel: "chromium", headless: false });
const page = await (await browser.newContext({ viewport: { width: 1280 + Math.floor(Math.random() * 200), height: 800 } })).newPage();
let visited = 0;

try {
  for (const t of shuffled) {
    const have = counts.get(key(t)) ?? 0;
    if (have >= t.want) continue;
    const q = new URLSearchParams({
      auto_make_model: `${t.make} ${t.model}`, min_auto_year: String(t.year), max_auto_year: String(t.year),
    }); // fmt: skip
    log(`search ${key(t)} (have ${have}/${t.want})`);
    await visit(page, `https://sfbay.craigslist.org/search/cta?${q}`);
    await sleep(humanDelay(3_000, 5_000)); // results render client-side
    const links = await page.$$eval('a[href*="/view/d/"]', (as) => [...new Set(as.map((a) => (a as HTMLAnchorElement).href.split("?")[0]!))]);
    log(`  ${links.length} results`);

    let got = have;
    for (const url of links.slice(0, t.want * 3)) {
      if (got >= t.want) break;
      if (seen.has(url)) continue;
      seen.add(url);
      await sleep(readTime()); // time spent on the previous page, before clicking the next
      if (shouldTakeBreak(visited)) {
        const b = breakTime();
        log(`  break ${Math.round(b / 1000)}s`);
        await sleep(b);
      }
      try {
        await visit(page, url);
      } catch (e) {
        if (e instanceof Blocked) throw e;
        log(`  - navigation failed (${String(e).slice(0, 60)}), moving on`); // a timeout is not a block
        continue;
      }
      visited++;
      await skim(page);
      const r = scrapeListing(new JSDOM(await page.content()).window.document as unknown as Document, new URL(url));
      if (r.ok && acceptListing(r.listing, t)) {
        const row = { ...r.listing, description: undefined }; // descriptions aren't needed for comps
        appendFileSync(OUT, JSON.stringify(row) + "\n");
        got++;
        log(`  + ${row.year} ${row.make} ${row.model} $${row.price} ${row.mileage}mi (${got}/${t.want})`);
      } else log(`  - skipped ${url.slice(-30)}: ${r.ok ? "not the target car / odd price" : r.reason}`);
    }
    await sleep(humanDelay(12_000, 30_000)); // between searches
  }
  log("done");
} catch (e) {
  if (e instanceof Blocked) log(`STOPPED: looks like a block (${e.message}). Progress is saved; rerun later to resume.`);
  else throw e;
} finally {
  await browser.close();
}
