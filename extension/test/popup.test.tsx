import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { Popup } from "../src/popup/Popup";

afterEach(() => vi.unstubAllGlobals());

function stub(handler: (m: { type: string }) => unknown) {
  const sendMessage = vi.fn(async (m: { type: string }) => handler(m));
  vi.stubGlobal("chrome", { runtime: { sendMessage } });
  return sendMessage;
}

it("logs in, then shows quota and a logout button", async () => {
  let signedIn = false;
  const send = stub((m) => {
    if (m.type === "auth_state") return signedIn ? { signedIn: true, email: "a@b.c" } : { signedIn: false };
    if (m.type === "login") return (signedIn = true), { ok: true };
    if (m.type === "api") return { ok: true, data: { analyze_limit: 10, analyze_remaining: 4 } };
  });
  render(<Popup />);
  await userEvent.type(await screen.findByPlaceholderText("Email"), "a@b.c");
  await userEvent.type(screen.getByPlaceholderText("Password"), "pw");
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
  expect(await screen.findByText("Signed in as a@b.c")).toBeInTheDocument();
  expect(screen.getByText(/4 of 10 analyses/)).toBeInTheDocument();
  expect(send).toHaveBeenCalledWith({ type: "login", email: "a@b.c", password: "pw" });
});

it("shows the server's message on a bad login", async () => {
  stub((m) => (m.type === "auth_state" ? { signedIn: false } : { ok: false, error: "Invalid login credentials" }));
  render(<Popup />);
  await userEvent.type(await screen.findByPlaceholderText("Email"), "a@b.c");
  await userEvent.type(screen.getByPlaceholderText("Password"), "x");
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Invalid login credentials");
});

it("logs out", async () => {
  let signedIn = true;
  stub((m) => {
    if (m.type === "auth_state") return signedIn ? { signedIn: true, email: "a@b.c" } : { signedIn: false };
    if (m.type === "logout") return void (signedIn = false);
    return { ok: true, data: { analyze_limit: 10, analyze_remaining: 4 } };
  });
  render(<Popup />);
  await userEvent.click(await screen.findByRole("button", { name: "Log out" }));
  expect(await screen.findByRole("button", { name: "Log in" })).toBeInTheDocument();
});

it("labels the login inputs for assistive tech", async () => {
  stub(() => ({ signedIn: false }));
  render(<Popup />);
  expect(await screen.findByLabelText("Email")).toBeInTheDocument();
  expect(screen.getByLabelText("Password")).toBeInTheDocument();
});
