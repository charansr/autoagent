// Supabase email/password auth over its REST API (no SDK: three calls). Tokens live in
// chrome.storage.session, which is memory-only, extension-only, and cleared on browser restart.

export interface Session {
  access_token: string;
  refresh_token: string;
  /** Unix seconds. */
  expires_at: number;
  email: string;
}

export interface SessionStore {
  get(): Promise<Session | null>;
  set(s: Session | null): Promise<void>;
}

export interface AuthDeps {
  fetch: typeof fetch;
  store: SessionStore;
  supabaseUrl: string;
  anonKey: string;
  now?: () => number; // seconds, injectable for tests
}

const REFRESH_MARGIN_S = 60;

export function chromeSessionStore(): SessionStore {
  return {
    get: async () => ((await chrome.storage.session.get("session")).session as Session | undefined) ?? null,
    set: async (s) => (s ? chrome.storage.session.set({ session: s }) : chrome.storage.session.remove("session")),
  };
}

export function createAuth(deps: AuthDeps) {
  const now = deps.now ?? (() => Math.floor(Date.now() / 1000));
  // Supabase refresh tokens are single-use: two concurrent refreshes would invalidate each other.
  let refreshing: Promise<Session | null> | null = null;

  async function token(grant: "password" | "refresh_token", body: object): Promise<Session | null | string> {
    const res = await deps.fetch(`${deps.supabaseUrl}/auth/v1/token?grant_type=${grant}`, {
      method: "POST",
      headers: { apikey: deps.anonKey, "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    const json = await res.json().catch(() => ({}));
    if (!res.ok) return json.error_description ?? json.msg ?? "Sign-in failed";
    return {
      access_token: json.access_token,
      refresh_token: json.refresh_token,
      expires_at: now() + (json.expires_in ?? 3600),
      email: json.user?.email ?? "",
    };
  }

  async function refresh(current: Session): Promise<Session | null> {
    refreshing ??= (async () => {
      const result = await token("refresh_token", { refresh_token: current.refresh_token });
      const session = typeof result === "string" ? null : result;
      await deps.store.set(session); // a failed refresh signs the user out
      return session;
    })().finally(() => (refreshing = null));
    return refreshing;
  }

  return {
    async login(email: string, password: string): Promise<{ ok: true } | { ok: false; error: string }> {
      const result = await token("password", { email, password });
      if (typeof result === "string") return { ok: false, error: result };
      await deps.store.set(result ?? null);
      return { ok: true };
    },
    logout: () => deps.store.set(null),
    async state() {
      const s = await deps.store.get();
      return { signedIn: !!s, email: s?.email };
    },
    /** A valid access token, refreshing first when it is about to expire; null when signed out. */
    async accessToken(opts: { forceRefresh?: boolean } = {}): Promise<string | null> {
      const s = await deps.store.get();
      if (!s) return null;
      if (!opts.forceRefresh && s.expires_at - now() > REFRESH_MARGIN_S) return s.access_token;
      return (await refresh(s))?.access_token ?? null;
    },
  };
}
export type Auth = ReturnType<typeof createAuth>;
