// Who is signed in, and the transport every shared component uses to reach the API.
import { createAuth, type Session, type SessionStore } from "@autoagent/shared/auth";
import type { Transport } from "@autoagent/shared/client";
import { createApi } from "@autoagent/shared/http";
import type { ApiResult } from "@autoagent/shared/types";
import { create } from "zustand";

const KEY = "autoagent.session";

// ponytail: localStorage keeps you signed in across tabs, at the price of being readable by any
// script on this origin (we load none from third parties). HttpOnly cookies need a server of our own.
const store: SessionStore = {
  get: async () => {
    try {
      return JSON.parse(localStorage.getItem(KEY) ?? "null") as Session | null;
    } catch {
      localStorage.removeItem(KEY); // corrupt entry: treat as signed out
      return null;
    }
  },
  set: async (s) => (s ? localStorage.setItem(KEY, JSON.stringify(s)) : localStorage.removeItem(KEY)),
};

const http = (...a: Parameters<typeof fetch>) => fetch(...a);
const auth = createAuth({
  fetch: http,
  store,
  supabaseUrl: import.meta.env.VITE_SUPABASE_URL ?? "",
  anonKey: import.meta.env.VITE_SUPABASE_ANON_KEY ?? "",
});
const api = createApi({ fetch: http, auth, origin: import.meta.env.VITE_API_ORIGIN ?? "http://localhost:8000" });

interface SessionState {
  status: "loading" | "in" | "out";
  email?: string;
  refresh(): Promise<void>;
  login(email: string, password: string): Promise<string | null>;
  signup(email: string, password: string): Promise<{ error: string } | { needsConfirmation: boolean }>;
  logout(): Promise<void>;
}

export const useSession = create<SessionState>()((set) => {
  const refresh = async () => {
    const s = await auth.state();
    set({ status: s.signedIn ? "in" : "out", email: s.email });
  };
  return {
    status: "loading",
    refresh,
    async login(email, password) {
      const r = await auth.login(email, password);
      if (!r.ok) return r.error;
      await refresh();
      return null;
    },
    async signup(email, password) {
      const r = await auth.signup(email, password);
      if (!r.ok) return { error: r.error };
      await refresh();
      return { needsConfirmation: r.needsConfirmation };
    },
    async logout() {
      await auth.logout();
      await refresh();
    },
  };
});

export const webTransport: Transport = {
  async call<T>(method: Parameters<Transport["call"]>[0], path: string, body?: unknown) {
    const r = (await api.call({ method, path, body })) as ApiResult<T>;
    if (!r.ok && r.signedOut) useSession.setState({ status: "out", email: undefined });
    return r;
  },
  chat(start, emit) {
    const abort = new AbortController();
    void api.chat(start, emit, abort.signal);
    return () => abort.abort();
  },
};
