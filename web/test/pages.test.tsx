import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { Compare } from "../src/features/compare/Compare";
import { ListingPage } from "../src/features/listing/ListingPage";
import { ProfileForm } from "../src/features/settings/ProfileForm";
import { Settings } from "../src/features/settings/Settings";
import { fail, fakeTransport, listing, ok, renderAt } from "./fake";

const quota = { analyze_limit: 10, analyze_remaining: 7, analyze_resets_at: null, spend_today_usd: 0.4, daily_budget_usd: 5, daily: [{ name: "Seller drafts", used: 3, limit: 20 }] };

describe("listing page", () => {
  it("says when safety records could not be reached", async () => {
    const down = listing({ score_components: { inputs: { vin_decoded: true, nhtsa_available: false } } });
    renderAt("/cars/a", "/cars/:id", <ListingPage />, fakeTransport({ "GET /api/v1/listings/a": () => ok(down) }));
    expect(await screen.findByText(/Federal safety records couldn't be reached/)).toBeInTheDocument();
  });

  it("shows the scorecard, a link to the original, and the copilot", async () => {
    renderAt("/cars/a", "/cars/:id", <ListingPage />, fakeTransport({ "GET /api/v1/listings/a": () => ok(listing()) }));
    expect(await screen.findByText("82")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View the original listing" })).toHaveAttribute("href", "https://example.test/a");
    expect(screen.getByRole("button", { name: "Saved ✓" })).toBeDisabled();
    expect(screen.getByRole("region", { name: "Ask AutoAgent" })).toBeInTheDocument();
  });

  it("says when the listing does not exist", async () => {
    renderAt("/cars/zz", "/cars/:id", <ListingPage />, fakeTransport({ "GET /api/v1/listings/zz": () => fail(404, "Listing not found") }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Listing not found");
  });

  it("never renders a javascript: URL as the original-listing link", async () => {
    renderAt("/cars/a", "/cars/:id", <ListingPage />, fakeTransport({ "GET /api/v1/listings/a": () => ok(listing({ url: "javascript:alert(1)" })) }));
    await screen.findByText("82");
    expect(screen.queryByRole("link", { name: "View the original listing" })).not.toBeInTheDocument();
  });
});

describe("compare", () => {
  const routes = {
    "GET /api/v1/listings/a": () => ok(listing()),
    "GET /api/v1/listings/b": () => ok(listing({ id: "b", make: "Toyota", model: "Camry", price: 8000, scores: { deal_score: 50, risk_score: 70, monthly_cost: 500 } })),
    "POST /api/v1/compare": () => ok({ a: {}, b: {}, narrative: "Buy the Civic." }),
  };

  it("puts both cars side by side, marks the better value, and writes a recommendation on request", async () => {
    const t = fakeTransport(routes);
    renderAt("/compare?a=a&b=b", "/compare", <Compare />, t);
    expect(await screen.findByRole("table")).toBeInTheDocument();
    const deal = screen.getByRole("row", { name: /Deal score/ });
    expect(deal).toHaveTextContent("82 (better)");
    expect(screen.getByRole("row", { name: /Asking price/ })).toHaveTextContent("$8,000 (better)");
    expect(screen.getByRole("row", { name: /Monthly cost/ })).toHaveTextContent("$500 (better)");
    expect(t.call).not.toHaveBeenCalledWith("POST", "/api/v1/compare", expect.anything()); // costs money: on request only
    await userEvent.click(screen.getByRole("button", { name: "Write a recommendation" }));
    expect(await screen.findByText("Buy the Civic.")).toBeInTheDocument();
  });

  it("asks for two cars when the URL has fewer", () => {
    renderAt("/compare", "/compare", <Compare />, fakeTransport(routes));
    expect(screen.getByText(/Pick two saved cars/)).toBeInTheDocument();
  });
});

describe("profile", () => {
  const profile = { id: "u", email: "a@b.co", zip_code: "94568", age_bracket: "25-34", monthly_mileage_est: 900, created_at: "2026-01-01T00:00:00Z" };

  it("settings shows the saved profile and today's limits, and saves edits", async () => {
    const t = fakeTransport({
      "GET /api/v1/auth/me": () => ok(profile),
      "GET /api/v1/quota": () => ok(quota),
      "PUT /api/v1/auth/me": (body) => ok({ ...profile, ...(body as object) }),
    });
    renderAt("/settings", "/settings", <Settings />, t);
    expect(await screen.findByText("3 of 20 used")).toBeInTheDocument();
    const zip = await screen.findByLabelText("ZIP code");
    expect(zip).toHaveValue("94568");
    expect(screen.getByText("7 of 10")).toBeInTheDocument();
    await userEvent.clear(zip);
    await userEvent.type(zip, "10001");
    await userEvent.click(screen.getByRole("button", { name: "Save profile" }));
    expect(t.call).toHaveBeenCalledWith("PUT", "/api/v1/auth/me", { zip_code: "10001", age_bracket: "25-34", monthly_mileage_est: 900 });
    expect(await screen.findByText("Profile saved")).toBeInTheDocument();
  });

  it("sends empty fields as null and reports a server error", async () => {
    const t = fakeTransport({ "PUT /api/v1/auth/me": () => fail(409, "Email already registered") });
    renderAt("/", "/", <ProfileForm submitLabel="Save profile" onSaved={() => {}} />, t);
    await userEvent.click(screen.getByRole("button", { name: "Save profile" }));
    expect(t.call).toHaveBeenCalledWith("PUT", "/api/v1/auth/me", { zip_code: null, age_bracket: null, monthly_mileage_est: null });
    expect(await screen.findByRole("alert")).toHaveTextContent("Email already registered");
  });
});
