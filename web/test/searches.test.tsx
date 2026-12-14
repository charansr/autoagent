import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Alerts } from "../src/features/searches/Alerts";
import { Searches } from "../src/features/searches/Searches";
import { fail, fakeTransport, ok, renderAt } from "./fake";

const search = {
  id: "p1", make: "Honda", model: "Civic", year_min: 2014, year_max: null, price_max: 12000, mileage_max: null,
  radius_miles: 50, min_deal_score: 70, min_risk_score: null, craigslist_site: null, notify_email: true, zip_code: "94568",
}; // fmt: skip

const alert = {
  id: "a1", listing_id: "L1", title: "2015 Honda Civic LX", price: 9000, url: "https://x.test", deal_score: 82,
  risk_score: 90, monthly_cost: 410, created_at: "2026-12-14T00:00:00Z", opened_at: null,
}; // fmt: skip

describe("saved searches", () => {
  it("describes each search, says what Craigslist needs, and adds a new one", async () => {
    const items = [search];
    const t = fakeTransport({
      "GET /api/v1/preferences": () => ok({ items: [...items] }),
      "POST /api/v1/preferences": (body) => {
        items.push({ ...search, id: "p2", ...(body as object) });
        return ok(items[1]);
      },
      "DELETE /api/v1/preferences/p1": () => {
        items.shift();
        return ok(null);
      },
    });
    renderAt("/searches", "/searches", <Searches />, t);
    expect(await screen.findByText("2014 or newer, up to $12,000, within 50 mi of 94568, deal score 70+")).toBeInTheDocument();
    expect(screen.getByText("Cars.com only")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Make"), { target: { value: "Toyota" } });
    fireEvent.change(screen.getByLabelText("Model"), { target: { value: "Corolla" } });
    fireEvent.change(screen.getByLabelText("Craigslist site"), { target: { value: "sfbay" } });
    fireEvent.click(screen.getByRole("button", { name: "Save search" }));
    expect(await screen.findByText("Toyota Corolla")).toBeInTheDocument();
    expect(t.call).toHaveBeenCalledWith("POST", "/api/v1/preferences", {
      make: "Toyota", model: "Corolla", year_min: null, year_max: null, price_max: null, mileage_max: null,
      radius_miles: 50, min_deal_score: null, min_risk_score: null, craigslist_site: "sfbay", notify_email: true,
    }); // fmt: skip

    fireEvent.click(screen.getByRole("button", { name: "Delete Honda Civic search" }));
    await waitFor(() => expect(screen.queryByText("Honda Civic")).not.toBeInTheDocument());
  });

  it("shows why a search could not be saved", async () => {
    const t = fakeTransport({
      "GET /api/v1/preferences": () => ok({ items: [] }),
      "POST /api/v1/preferences": () => fail(409, "Add your ZIP code in your profile first."),
    });
    renderAt("/searches", "/searches", <Searches />, t);
    fireEvent.change(await screen.findByLabelText("Make"), { target: { value: "Kia" } });
    fireEvent.change(screen.getByLabelText("Model"), { target: { value: "Rio" } });
    fireEvent.click(screen.getByRole("button", { name: "Save search" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Add your ZIP code");
  });
});

describe("alerts", () => {
  it("lists new matches and marks one opened", async () => {
    const t = fakeTransport({
      "GET /api/v1/alerts": () => ok({ items: [alert, { ...alert, id: "a2", title: "Seen car", opened_at: "2026-12-14T01:00:00Z" }] }),
      "POST /api/v1/alerts/a1/opened": () => ok(null),
    });
    renderAt("/cars", "/cars", <Alerts />, t);
    const link = await screen.findByRole("link", { name: "2015 Honda Civic LX" });
    expect(link).toHaveAttribute("href", "/cars/L1");
    expect(screen.queryByText("Seen car")).not.toBeInTheDocument();
    fireEvent.click(link);
    expect(t.call).toHaveBeenCalledWith("POST", "/api/v1/alerts/a1/opened");
  });

  it("stays out of the way when there is nothing new or the request fails", async () => {
    const t = fakeTransport({});
    const { container } = renderAt("/cars", "/cars", <Alerts />, t);
    await waitFor(() => expect(t.call).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
