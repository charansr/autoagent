import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { Dashboard } from "../src/features/dashboard/Dashboard";
import { sortItems } from "../src/features/dashboard/sort";
import { fail, fakeTransport, item, ok, renderAt } from "./fake";

const civic = item();
const camry = item({ id: "b", make: "Toyota", model: "Camry", deal_score: 90, risk_score: 40, monthly_cost: 700, price: 12000, saved_at: "2026-11-01T00:00:00Z" });
const unscored = item({ id: "c", make: "Ford", model: "Focus", price: 10000, deal_score: null, risk_score: null, monthly_cost: null });

const page = (items: unknown[], next: string | null = null) => () => ok({ items, next_cursor: next });
const show = (routes: Parameters<typeof fakeTransport>[0]) => {
  const t = fakeTransport(routes);
  renderAt("/cars", "/cars", <Dashboard />, t);
  return t;
};
const names = () => screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);

describe("sortItems", () => {
  it("orders by the chosen score and keeps unscored cars last either way", () => {
    const all = [unscored, civic, camry];
    expect(sortItems(all, "deal").map((i) => i.id)).toEqual(["b", "a", "c"]);
    expect(sortItems(all, "risk").map((i) => i.id)).toEqual(["a", "b", "c"]);
    expect(sortItems(all, "monthly").map((i) => i.id)).toEqual(["a", "b", "c"]);
    expect(sortItems(all, "price").map((i) => i.id)).toEqual(["a", "c", "b"]);
    expect(all[0]).toBe(unscored); // input untouched
  });
});

describe("dashboard", () => {
  it("lists saved cars and re-sorts them", async () => {
    show({ "GET /api/v1/dashboard/listings?limit=50": page([civic, camry]) });
    await screen.findByText("2015 Honda Civic");
    expect(names()).toEqual(["2015 Honda Civic", "2015 Toyota Camry"]); // newest saved first
    await userEvent.selectOptions(screen.getByLabelText("Sort by"), "deal");
    expect(names()).toEqual(["2015 Toyota Camry", "2015 Honda Civic"]);
  });

  it("switches between list and grid", async () => {
    show({ "GET /api/v1/dashboard/listings?limit=50": page([civic]) });
    await screen.findByText("2015 Honda Civic");
    const grid = screen.getByRole("button", { name: "Grid" });
    await userEvent.click(grid);
    expect(grid).toHaveAttribute("aria-pressed", "true");
  });

  it("offers to compare exactly two selected cars", async () => {
    show({ "GET /api/v1/dashboard/listings?limit=50": page([civic, camry]) });
    await userEvent.click(await screen.findByLabelText("Select 2015 Honda Civic to compare"));
    expect(screen.queryByRole("link", { name: "Compare 2 cars" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Select 2015 Toyota Camry to compare"));
    expect(screen.getByRole("link", { name: "Compare 2 cars" })).toHaveAttribute("href", "/compare?a=a&b=b");
  });

  it("removes a saved car", async () => {
    show({
      "GET /api/v1/dashboard/listings?limit=50": page([civic]),
      "DELETE /api/v1/listings/a/save": () => ok(null),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Remove 2015 Honda Civic" }));
    expect(await screen.findByText(/No saved cars yet/)).toBeInTheDocument();
  });

  it("loads the next page on request", async () => {
    show({
      "GET /api/v1/dashboard/listings?limit=50": page([civic], "n1"),
      "GET /api/v1/dashboard/listings?limit=50&cursor=n1": page([camry]),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Load more cars" }));
    expect(await screen.findByText("2015 Toyota Camry")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Load more cars" })).not.toBeInTheDocument();
  });

  it("tells a new user how to add cars, and shows errors with retry", async () => {
    let broken = true;
    show({ "GET /api/v1/dashboard/listings?limit=50": () => (broken ? fail(0) : ok({ items: [], next_cursor: null })) });
    const alert = await screen.findByRole("alert");
    broken = false;
    await userEvent.click(within(alert).getByRole("button", { name: "Retry" }));
    expect(await screen.findByText(/No saved cars yet/)).toBeInTheDocument();
  });
});
