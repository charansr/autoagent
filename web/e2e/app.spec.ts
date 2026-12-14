import { expect, test, type Page } from "@playwright/test";
import { execFileSync, spawn } from "node:child_process";
import { apiEnv } from "../playwright.config";

const shot = (page: Page, name: string) =>
  process.env.SCREENSHOTS ? page.screenshot({ path: `${process.env.SCREENSHOTS}/${name}.png`, fullPage: true }) : null;

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Email").fill("demo@example.com");
  await page.getByLabel("Password").fill("demo-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Saved cars" })).toBeVisible();
}

test("landing page and sign-up with onboarding", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("used car");
  await shot(page, "landing");
  await page.getByRole("link", { name: "Create an account" }).click();
  await page.getByLabel("Email").fill(`new-${Date.now()}@example.com`);
  await page.getByLabel("Password").fill("secret-1");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Tell us how you drive" })).toBeVisible();
  await page.getByLabel("ZIP code").fill("94568");
  await shot(page, "onboarding");
  await page.getByRole("button", { name: "Save and continue" }).click();
  await expect(page.getByText("No saved cars yet")).toBeVisible();
  await shot(page, "dashboard-empty");
});

test("dashboard, listing, copilot and compare against the real API", async ({ page }) => {
  await signIn(page);
  await expect(page.getByRole("heading", { level: 2 })).toHaveCount(3);
  await page.getByLabel("Sort by").selectOption("price");
  await expect(page.getByRole("heading", { level: 2 }).first()).toHaveText("2016 Ford Focus");
  await shot(page, "dashboard");

  await page.getByRole("link", { name: "2015 Honda Civic" }).click();
  await expect(page.getByRole("region", { name: "Scorecard" })).toBeVisible();
  await page.getByText("Why these scores?").click();
  await expect(page.getByText(/Stub answer/).first()).toBeVisible();
  await page.getByLabel("Your question").fill("Is it reliable?");
  await page.getByRole("button", { name: "Ask" }).click();
  await expect(page.getByRole("button", { name: "Helpful", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Helpful", exact: true }).click();
  await page.getByRole("button", { name: "Draft message" }).click();
  await expect(page.getByRole("link", { name: "Open in email" })).toBeVisible();
  await shot(page, "listing");

  await page.getByRole("link", { name: "Back to saved cars" }).click();
  await page.getByLabel("Select 2015 Honda Civic to compare").check();
  await page.getByLabel("Select 2013 Toyota Camry to compare").check();
  await page.getByRole("link", { name: "Compare 2 cars" }).click();
  await expect(page.getByRole("table")).toBeVisible();
  await page.getByRole("button", { name: "Write a recommendation" }).click();
  await expect(page.getByText(/Stub answer/)).toBeVisible();
  await shot(page, "compare");

  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByLabel("ZIP code")).toHaveValue("94568");
  await shot(page, "settings");
});

test("works on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await shot(page, "landing-mobile");
  const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(await overflow()).toBeLessThanOrEqual(0);
  await signIn(page);
  await shot(page, "dashboard-mobile");
  expect(await overflow()).toBeLessThanOrEqual(0);
  await page.getByRole("link", { name: "2015 Honda Civic" }).click();
  await expect(page.getByRole("region", { name: "Scorecard" })).toBeVisible();
  await shot(page, "listing-mobile");
  expect(await overflow()).toBeLessThanOrEqual(0);
});

test("a saved search turns a new listing into an alert, through a real Celery worker", async ({ page }) => {
  test.setTimeout(90_000);
  const env = { ...process.env, ...apiEnv, PYTHONPATH: "." };
  const py = process.env.PYTHON ?? ".venv/bin/python";
  // A queue left over from an interrupted run would make this pass or fail for the wrong reason.
  execFileSync(py, ["-m", "celery", "-A", "app.worker", "purge", "-f", "-Q", "scrape,score,notify"], { cwd: "..", env });
  const worker = spawn(py, ["-m", "celery", "-A", "app.worker", "worker", "-Q", "scrape,score,notify", "--pool=solo", "--loglevel=warning"], {
    cwd: "..",
    env,
    stdio: "inherit",
  });
  try {
    await signIn(page);
    await page.getByRole("link", { name: "Searches" }).click();
    await page.getByLabel("Make").fill("Honda");
    await page.getByLabel("Model").fill("Civic");
    await page.getByRole("button", { name: "Save search" }).click();
    await expect(page.getByRole("heading", { name: "Honda Civic" })).toBeVisible();
    await shot(page, "searches");

    // What Celery Beat does every two hours.
    execFileSync(py, ["-c", "from app.worker import scrape_listings; scrape_listings.delay()"], { cwd: "..", env });

    await expect(async () => {
      await page.goto("/cars");
      await expect(page.getByRole("link", { name: "2016 Honda Civic EX, clean title" })).toBeVisible({ timeout: 2000 });
    }).toPass({ timeout: 60_000 });
    await shot(page, "dashboard-alert");
    await page.getByRole("link", { name: "2016 Honda Civic EX, clean title" }).click();
    await expect(page.getByRole("region", { name: "Scorecard" })).toBeVisible();
  } finally {
    worker.kill("SIGTERM");
  }
});
