import { chromium, test as base, type BrowserContext, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

export const STUB = "http://localhost:8765";

/** Persistent context with the built extension loaded. Needs full Chromium (new headless mode). */
export async function launch(dist: string, headless = true): Promise<{ context: BrowserContext; extId: string }> {
  const context = await chromium.launchPersistentContext(mkdtempSync(path.join(tmpdir(), "aa-e2e-")), {
    channel: "chromium",
    headless,
    args: [`--disable-extensions-except=${dist}`, `--load-extension=${dist}`],
  });
  const sw = context.serviceWorkers()[0] ?? (await context.waitForEvent("serviceworker"));
  return { context, extId: new URL(sw.url()).host };
}

export const stub = {
  reset: () => fetch(`${STUB}/__reset`, { method: "POST" }),
  scenario: (s: object) => fetch(`${STUB}/__scenario`, { method: "POST", body: JSON.stringify(s), headers: { "content-type": "application/json" } }),
  requests: async (): Promise<{ method: string; path: string; body?: Record<string, unknown> }[]> =>
    (await fetch(`${STUB}/__requests`)).json(),
};

const fixture = (name: string) => readFileSync(path.join("test/fixtures", name), "utf8");

/** Serve a saved fixture as the real listing URL (content scripts match on the URL). */
export async function serveListing(context: BrowserContext, url: string, file: string) {
  await context.route(url, (r) => r.fulfill({ contentType: "text/html", body: fixture(file) }));
}

export const sidebar = (page: Page) => page.locator("#autoagent-root");

export const test = base.extend<{ ext: { context: BrowserContext; extId: string } }>({
  ext: async ({}, use) => {
    await stub.reset();
    const ext = await launch(path.resolve("dist-e2e"));
    await use(ext);
    await ext.context.close();
  },
});
export { expect } from "@playwright/test";

/** Log in through the real popup UI. */
export async function login(ext: { context: BrowserContext; extId: string }, email: string, password: string) {
  const popup = await ext.context.newPage();
  await popup.goto(`chrome-extension://${ext.extId}/src/popup/index.html`);
  await popup.getByPlaceholder("Email").fill(email);
  await popup.getByPlaceholder("Password").fill(password);
  await popup.getByRole("button", { name: "Log in" }).click();
  return popup;
}
