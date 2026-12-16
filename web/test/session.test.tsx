import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../src/App";
import { useSession } from "../src/lib/session";

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const token = { access_token: "t", refresh_token: "r", expires_in: 3600, user: { email: "a@b.co" } };

function at(url: string) {
  render(
    <MemoryRouter initialEntries={[url]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <App />
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  useSession.setState({ status: "out", email: undefined });
});

describe("session and routing", () => {
  it("sends a signed-out visitor from a private page to sign in", async () => {
    useSession.setState({ status: "out" });
    at("/cars");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("signs in and lands on saved cars", async () => {
    useSession.setState({ status: "out" });
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.includes("/auth/v1/token")) return json(200, token);
      if (url.endsWith("/api/v1/auth/me")) return json(200, { id: "u", email: "a@b.co" });
      return json(200, { items: [], next_cursor: null });
    }));
    at("/login");
    await userEvent.type(screen.getByLabelText("Email"), "a@b.co");
    await userEvent.type(screen.getByLabelText("Password"), "secret1");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Saved cars" })).toBeInTheDocument();
  });

  it("shows the server's message for a bad password", async () => {
    useSession.setState({ status: "out" });
    vi.stubGlobal("fetch", vi.fn(async () => json(400, { error_description: "Invalid login credentials" })));
    at("/login");
    await userEvent.type(screen.getByLabelText("Email"), "a@b.co");
    await userEvent.type(screen.getByLabelText("Password"), "wrong-password");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid login credentials");
  });

  it("re-enables the form and shows an error when sign-in throws", async () => {
    useSession.setState({ status: "out" });
    vi.spyOn(useSession.getState(), "login").mockRejectedValue(new Error("boom"));
    at("/login");
    await userEvent.type(screen.getByLabelText("Email"), "a@b.co");
    await userEvent.type(screen.getByLabelText("Password"), "secret1");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/try again/i);
    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
  });

  it("treats corrupt stored session JSON as signed out and clears it", async () => {
    localStorage.setItem("autoagent.session", "{not json");
    await useSession.getState().refresh();
    expect(useSession.getState().status).toBe("out");
    expect(localStorage.getItem("autoagent.session")).toBeNull();
  });

  it("tells a new user to confirm their email when Supabase requires it", async () => {
    useSession.setState({ status: "out" });
    vi.stubGlobal("fetch", vi.fn(async () => json(200, { id: "u", email: "a@b.co" })));
    at("/signup");
    await userEvent.type(screen.getByLabelText("Email"), "a@b.co");
    await userEvent.type(screen.getByLabelText("Password"), "secret1");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText(/Check your email/)).toBeInTheDocument();
  });

  it("asks a user with no profile row to finish setting up", async () => {
    useSession.setState({ status: "in", email: "a@b.co" });
    localStorage.setItem("autoagent.session", JSON.stringify({ access_token: "t", refresh_token: "r", expires_at: 9e9, email: "a@b.co" }));
    vi.stubGlobal("fetch", vi.fn(async () => json(404, { detail: "User not found" })));
    at("/cars");
    expect(await screen.findByRole("heading", { name: "Tell us how you drive" })).toBeInTheDocument();
  });

  it("continues to saved cars once the profile is created (no redirect loop)", async () => {
    useSession.setState({ status: "in", email: "a@b.co" });
    localStorage.setItem("autoagent.session", JSON.stringify({ access_token: "t", refresh_token: "r", expires_at: 9e9, email: "a@b.co" }));
    let created = false;
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "PUT") return (created = true), json(200, { id: "u" });
      if (url.endsWith("/api/v1/auth/me")) return created ? json(200, { id: "u" }) : json(404, { detail: "User not found" });
      return json(200, { items: [], next_cursor: null });
    }));
    at("/cars");
    await userEvent.click(await screen.findByRole("button", { name: "Save and continue" }));
    expect(await screen.findByRole("heading", { name: "Saved cars" })).toBeInTheDocument();
  });

  it("shows the product page to visitors at the root", async () => {
    useSession.setState({ status: "out" });
    at("/");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent(/used car/i);
  });
});
