import { expect, it } from "vitest";
import { resolveOrigins } from "../manifest.origins";

it("falls back to localhost / wildcard supabase outside production", () => {
  expect(resolveOrigins({}, "development")).toEqual({ apiOrigin: "http://localhost:8000", supabaseOrigin: "https://*.supabase.co" });
});

it("throws in production when either origin is missing", () => {
  expect(() => resolveOrigins({ VITE_SUPABASE_URL: "https://x.supabase.co" }, "production")).toThrow(/VITE_API_ORIGIN/);
  expect(() => resolveOrigins({ VITE_API_ORIGIN: "https://api.test" }, "production")).toThrow(/VITE_SUPABASE_URL/);
});

it("uses the provided origins in production", () => {
  expect(resolveOrigins({ VITE_API_ORIGIN: "https://api.test", VITE_SUPABASE_URL: "https://x.supabase.co/rest" }, "production")).toEqual({
    apiOrigin: "https://api.test",
    supabaseOrigin: "https://x.supabase.co",
  });
});
