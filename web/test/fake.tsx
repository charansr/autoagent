// A scripted Transport: each test lists the routes it expects; anything else is a visible 404.
import { TransportProvider, type Transport } from "@autoagent/shared/client";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";

type Handler = (body: unknown) => unknown;

export const ok = (data: unknown) => ({ ok: true, data });
export const fail = (status: number, error = "nope") => ({ ok: false, status, error });

export function fakeTransport(routes: Record<string, Handler>) {
  const call = vi.fn(async (method: string, path: string, body?: unknown) => {
    const h = routes[`${method} ${path}`];
    return h ? h(body) : fail(404, `unmocked ${method} ${path}`);
  });
  return { call, chat: vi.fn(() => () => {}) } as unknown as Transport & { call: typeof call };
}

export function renderAt(url: string, path: string, element: ReactElement, transport: Transport) {
  return render(
    <TransportProvider value={transport}>
      <MemoryRouter initialEntries={[url]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <Routes>
          <Route path={path} element={element} />
          <Route path="*" element={<p>other page</p>} />
        </Routes>
      </MemoryRouter>
    </TransportProvider>,
  );
}

export const item = (over: Record<string, unknown> = {}) => ({
  id: "a", platform: "craigslist", title: "2015 Honda Civic LX", price: 9000, year: 2015, make: "Honda",
  model: "Civic", mileage: 80000, url: "https://example.test/a", deal_score: 60, risk_score: 90,
  monthly_cost: 500, saved_at: "2026-12-01T00:00:00Z", ...over,
}); // fmt: skip

export const listing = (over: Record<string, unknown> = {}) => ({
  id: "a", platform: "craigslist", title: "2015 Honda Civic LX", price: 9000, year: 2015, make: "Honda",
  model: "Civic", mileage: 80000, description: "one owner", status: "active",
  url: "https://example.test/a", saved: true,
  scores: { deal_score: 82, risk_score: 41, monthly_cost: 612 },
  score_components: { cost: { loan_payment: 170, fuel_cost: 130 }, inputs: { vin_decoded: true } },
  explanation: null, ...over,
}); // fmt: skip
