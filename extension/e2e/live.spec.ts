import { chromium, expect, test, type BrowserContext, type Page } from "@playwright/test";
import path from "node:path";
import { launch, sidebar } from "./fixtures";

const API = process.env.VITE_API_ORIGIN ?? "http://localhost:8000";
let ext: { context: BrowserContext; extId: string };

test.beforeAll(async () => {
  test.skip(!process.env.E2E_EMAIL || !process.env.E2E_PASSWORD, "set E2E_EMAIL/E2E_PASSWORD in extension/.env.e2e");
  const up = await fetch(`${API}/health`).then((r) => r.ok, () => false);
  test.skip(!up, `API not reachable at ${API}: run \`make dev\``);
  // Headed: Cloudflare 403s headless Chromium on cars.com (verified), headed passes.
  ext = await launch(path.resolve("dist-live"), false);
  const popup = await ext.context.newPage();
  await popup.goto(`chrome-extension://${ext.extId}/src/popup/index.html`);
  await popup.getByPlaceholder("Email").fill(process.env.E2E_EMAIL!);
  await popup.getByPlaceholder("Password").fill(process.env.E2E_PASSWORD!);
  await popup.getByRole("button", { name: "Log in" }).click();
  await expect(popup.getByText(`Signed in as ${process.env.E2E_EMAIL}`), "real Supabase login").toBeVisible({ timeout: 15_000 });
  await popup.close();
});
test.afterAll(async () => ext?.context.close());

/** Open search results and return up to `n` listing URLs, or [] if the site blocked us. */
async function findListings(page: Page, searchUrl: string, linkSelector: string, n: number): Promise<string[]> {
  await page.goto(searchUrl, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(4000); // both sites render results client-side
  const links = await page.$$eval(linkSelector, (as) => [...new Set(as.map((a) => (a as HTMLAnchorElement).href.split("?")[0]!))]);
  return links.slice(0, n);
}

/** Visit listings until one produces a scorecard; fail with every reason if none does. */
async function firstScoredListing(urls: string[]): Promise<{ page: Page; url: string }> {
  const reasons: string[] = [];
  for (const url of urls) {
    const page = await ext.context.newPage();
    await page.goto(url, { waitUntil: "domcontentloaded" });
    const bar = sidebar(page);
    const outcome = await Promise.race([
      bar.getByLabel("Scorecard").waitFor({ timeout: 90_000 }).then(() => "ok"),
      bar.getByRole("alert").waitFor({ timeout: 90_000 }).then(async () => `alert: ${await bar.getByRole("alert").innerText()}`),
    ]).catch(() => "sidebar never rendered");
    if (outcome === "ok") return { page, url };
    reasons.push(`${url} -> ${outcome}`);
    await page.close();
  }
  throw new Error(`No listing produced a scorecard:\n${reasons.join("\n")}`);
}

async function checkScorecard(page: Page) {
  const bar = sidebar(page);
  const card = bar.getByLabel("Scorecard");
  await expect(card.getByText("Deal score")).toBeVisible();
  await expect(card.getByText("Risk score")).toBeVisible();
  await expect(card.getByText(/\$[\d,]+\/mo|—/).first()).toBeVisible();
  await expect(bar.getByRole("alert")).toHaveCount(0);
  await expect(bar.getByText(/analyses left this hour/)).toBeVisible();
}

test("craigslist: real listing -> scorecard -> copilot answer", async () => {
  const search = await ext.context.newPage();
  const urls = await findListings(search, "https://sfbay.craigslist.org/search/cta?auto_make_model=toyota+camry", 'a[href*="/view/d/"], a[href*="/cto/d/"]', 3);
  await search.close();
  test.skip(urls.length === 0, "Craigslist search returned no listings (blocked or changed)");

  const { page, url } = await firstScoredListing(urls);
  console.log("craigslist listing:", url);
  await checkScorecard(page);

  const bar = sidebar(page);
  await bar.getByPlaceholder("Is this a reliable car?").fill("Is this a reliable car?");
  await bar.getByRole("button", { name: "Ask" }).click();
  const answer = bar.getByRole("listitem").last().locator("div").first();
  await expect(answer).not.toHaveText(/^(…)?$/, { timeout: 90_000 });
  await expect(bar.getByRole("button", { name: "Helpful", exact: true })).toBeVisible({ timeout: 90_000 }); // appears on `done`
  expect((await answer.innerText()).length).toBeGreaterThan(20);
  await expect(bar.getByRole("alert")).toHaveCount(0);
});

test("cars.com: real listing -> scorecard", async () => {
  // Cloudflare fingerprints the session: a search page and then a detail page in the same browser,
  // or a second detail page, gets "Sorry, you have been blocked". So discover links in a throwaway
  // browser and open exactly one detail page in the extension's browser.
  const scout = await chromium.launch({ channel: "chromium", headless: false });
  const urls = await findListings(await scout.newPage(), "https://www.cars.com/shopping/results/?stock_type=used&makes[]=toyota&models[]=toyota-camry&zip=94103&maximum_distance=50", 'a[href*="/vehicledetail/"]', 1);
  await scout.close();
  test.skip(urls.length === 0, "Cars.com search returned no listings (blocked by Cloudflare or changed)");

  const page = await ext.context.newPage();
  await page.goto(urls[0]!, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(3000);
  test.skip((await page.title()).includes("Attention Required"), "Cloudflare blocked the detail page (bot protection, not a scraper failure)");

  const bar = sidebar(page);
  await expect(bar.getByLabel("Scorecard"), `scorecard for ${urls[0]}: ${await bar.innerText().catch(() => "")}`).toBeVisible({ timeout: 90_000 });
  console.log("cars.com listing:", urls[0]);
  await checkScorecard(page);
});
