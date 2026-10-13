import { expect, login, serveListing, sidebar, stub, test } from "./fixtures";

const CL = "https://www.craigslist.org/view/d/pleasanton-2007-toyota-camry-xle/vj8xgsq3UKwG3Z8RrGhLHX";
const CARS = "https://www.cars.com/vehicledetail/9da9480b-934c-4014-97ca-841521eaa45d/";

test.describe("popup login", () => {
  test("bad password shows the server message; good password shows the signed-in view", async ({ ext }) => {
    const popup = await login(ext, "test@example.com", "wrong");
    await expect(popup.getByRole("alert")).toHaveText("Invalid login credentials");
    await popup.getByPlaceholder("Password").fill("pw");
    await popup.getByRole("button", { name: "Log in" }).click();
    await expect(popup.getByText("Signed in as test@example.com")).toBeVisible();
    await expect(popup.getByText("7 of 10 analyses left this hour")).toBeVisible();
    await popup.getByRole("button", { name: "Log out" }).click();
    await expect(popup.getByRole("button", { name: "Log in" })).toBeVisible();
  });
});

test.describe("sidebar", () => {
  test("signed out: asks the user to sign in", async ({ ext }) => {
    await serveListing(ext.context, CL, "craigslist-camry-2007.html");
    const page = await ext.context.newPage();
    await page.goto(CL);
    await expect(sidebar(page).getByText(/Sign in from the AutoAgent toolbar/)).toBeVisible();
  });

  test("craigslist: scrapes the page, sends the right payload, renders the scorecard", async ({ ext }) => {
    await login(ext, "test@example.com", "pw").then((p) => p.getByText("Signed in as").waitFor());
    await serveListing(ext.context, CL, "craigslist-camry-2007.html");
    const page = await ext.context.newPage();
    await page.goto(CL);

    const bar = sidebar(page);
    await expect(bar.getByText("82")).toBeVisible();
    await expect(bar.getByText("Great deal")).toBeVisible(); // 82 -> green band
    await expect(bar.getByText("High risk")).toBeVisible(); // 41 -> orange band
    await expect(bar.getByText("$612/mo")).toBeVisible();
    await expect(bar.getByText("7 of 10 analyses left this hour")).toBeVisible();

    const analyze = (await stub.requests()).find((r) => r.path === "/api/v1/analyze");
    expect(analyze?.body).toMatchObject({
      url: CL, platform: "craigslist", price: 5500, year: 2007, make: "Toyota", model: "Camry",
      mileage: 158635, user_monthly_miles: 900, user_age_bracket: "25-34",
    }); // fmt: skip
  });

  test("cars.com: scrapes price, mileage, VIN and history", async ({ ext }) => {
    await login(ext, "test@example.com", "pw").then((p) => p.getByText("Signed in as").waitFor());
    await serveListing(ext.context, CARS, "cars-camry-2017.html");
    const page = await ext.context.newPage();
    await page.goto(CARS);
    await expect(sidebar(page).getByText("Great deal")).toBeVisible();
    const analyze = (await stub.requests()).find((r) => r.path === "/api/v1/analyze");
    expect(analyze?.body).toMatchObject({ platform: "cars_com", price: 18489, mileage: 52272, year: 2017, make: "Toyota", model: "Camry" });
    expect(String(analyze?.body?.description)).toContain("VIN: 4T1BF1FK3HU449338");
  });

  test("no-VIN listing is labelled estimated", async ({ ext }) => {
    await stub.scenario({ noVin: true });
    await login(ext, "test@example.com", "pw").then((p) => p.getByText("Signed in as").waitFor());
    await serveListing(ext.context, CL, "craigslist-camry-2007.html");
    const page = await ext.context.newPage();
    await page.goto(CL);
    await expect(sidebar(page).getByText(/Estimated \(no VIN\)/)).toBeVisible();
    await expect(sidebar(page).getByText(/low confidence/)).toBeVisible();
  });

  test("first-time user is onboarded automatically so copilot/save work", async ({ ext }) => {
    await stub.scenario({ needsOnboard: true });
    await login(ext, "test@example.com", "pw").then((p) => p.getByText("Signed in as").waitFor());
    await serveListing(ext.context, CL, "craigslist-camry-2007.html");
    const page = await ext.context.newPage();
    await page.goto(CL);
    await expect(sidebar(page).getByText("82")).toBeVisible();
    const reqs = await stub.requests();
    expect(reqs.find((r) => r.path === "/api/v1/auth/onboard")?.body).toEqual({ email: "test@example.com" });
    // onboarding happens before analyze, so the FK to users is satisfied for later writes
    expect(reqs.findIndex((r) => r.path === "/api/v1/auth/onboard")).toBeLessThan(reqs.findIndex((r) => r.path === "/api/v1/analyze"));
  });

  test("unreadable page shows the fallback and never calls the API", async ({ ext }) => {
    await login(ext, "test@example.com", "pw").then((p) => p.getByText("Signed in as").waitFor());
    await ext.context.route(CL, (r) => r.fulfill({ contentType: "text/html", body: "<html><body><span id='titletextonly'>x</span></body></html>" }));
    const page = await ext.context.newPage();
    await page.goto(CL);
    // the content script retries for 8s (page may still be hydrating) before giving up
    await expect(sidebar(page).getByText(/Unable to read this listing \(/)).toBeVisible({ timeout: 15_000 });
    expect((await stub.requests()).some((r) => r.path === "/api/v1/analyze")).toBe(false);
  });

  for (const [status, text] of [[429, /hit the limit/], [503, /daily AI budget is used up/]] as const) {
    test(`friendly ${status} state`, async ({ ext }) => {
      await stub.scenario({ analyze: status });
      await login(ext, "test@example.com", "pw").then((p) => p.getByText("Signed in as").waitFor());
      await serveListing(ext.context, CL, "craigslist-camry-2007.html");
      const page = await ext.context.newPage();
      await page.goto(CL);
      await expect(sidebar(page).getByRole("alert")).toContainText(text);
    });
  }

  test("explain, save and draft message", async ({ ext }) => {
    await login(ext, "test@example.com", "pw").then((p) => p.getByText("Signed in as").waitFor());
    await serveListing(ext.context, CL, "craigslist-camry-2007.html");
    const page = await ext.context.newPage();
    await page.goto(CL);
    const bar = sidebar(page);
    await bar.getByText("Why these scores?").click();
    await expect(bar.getByText("Risk paragraph.")).toBeVisible();
    await bar.getByRole("button", { name: "Save listing" }).click();
    await expect(bar.getByRole("button", { name: "Saved ✓" })).toBeDisabled();
    await bar.getByRole("button", { name: "Draft message" }).click();
    await expect(bar.getByText("Would you take $5,000?")).toBeVisible();
    await expect(bar.getByRole("link", { name: "Open in email" })).toHaveAttribute("href", "mailto:?subject=x");
  });

  test("copilot streams through the worker, shows the tool, and records feedback", async ({ ext }) => {
    await login(ext, "test@example.com", "pw").then((p) => p.getByText("Signed in as").waitFor());
    await serveListing(ext.context, CL, "craigslist-camry-2007.html");
    const page = await ext.context.newPage();
    await page.goto(CL);
    const bar = sidebar(page);
    await bar.getByPlaceholder("Is this a reliable car?").fill("Is it fairly priced?");
    await bar.getByRole("button", { name: "Ask" }).click();
    await expect(bar.getByText("Using market_pricing…")).toBeVisible();
    await expect(bar.getByText("It is fairly priced.")).toBeVisible();
    await expect(bar.getByText("Let me check.")).toHaveCount(0); // pre-tool preamble is dropped
    await bar.getByRole("button", { name: "Helpful", exact: true }).click();
    await expect.poll(async () => (await stub.requests()).find((r) => r.path === "/api/v1/feedback")?.body).toEqual({ copilot_turn_id: "T1", rating: 1 });
    const chat = (await stub.requests()).find((r) => r.path === "/api/v1/chat/L1");
    expect(chat?.body).toMatchObject({ message: "Is it fairly priced?" });
  });

  test("chat rate limit is shown with the reset time and removes the unanswered bubbles", async ({ ext }) => {
    await stub.scenario({ chat: 429 });
    await login(ext, "test@example.com", "pw").then((p) => p.getByText("Signed in as").waitFor());
    await serveListing(ext.context, CL, "craigslist-camry-2007.html");
    const page = await ext.context.newPage();
    await page.goto(CL);
    const bar = sidebar(page);
    await bar.getByPlaceholder("Is this a reliable car?").fill("hi");
    await bar.getByRole("button", { name: "Ask" }).click();
    await expect(bar.getByRole("alert")).toContainText(/hit the limit/);
    await expect(bar.getByRole("listitem")).toHaveCount(0);
  });
});
