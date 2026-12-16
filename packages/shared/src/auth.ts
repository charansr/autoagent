// Supabase email/password auth over its REST API (no SDK: three calls). Where the session is kept
// is the caller's choice: chrome.storage.session in the extension, localStorage in the web app.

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
const NETWORK_ERROR = "Network error, check your connection and try again";

export function createAuth(deps: AuthDeps) {
  const now = deps.now ?? (() => Math.floor(Date.now() / 1000));
  // Supabase refresh tokens are single-use: two concurrent refreshes would invalidate each other.
  let refreshing: Promise<Session | null> | null = null;

  async function token(grant: "password" | "refresh_token", body: object): Promise<Session | { error: string; status: number }> {
    const res = await deps
      .fetch(`${deps.supabaseUrl}/auth/v1/token?grant_type=${grant}`, {
        method: "POST",
        headers: { apikey: deps.anonKey, "content-type": "application/json" },
        body: JSON.stringify(body),
      })
      .catch(() => null);
    if (!res) return { error: NETWORK_ERROR, status: 0 };
    const json = await res.json().catch(() => ({}));
    if (!res.ok) return { error: json.error_description ?? json.msg ?? "Sign-in failed", status: res.status };
    return toSession(json);
  }

  function toSession(
    json: { access_token: string; refresh_token: string; expires_in?: number; user?: { email?: string } },
    email = "",
  ): Session {
    return {
      access_token: json.access_token,
      refresh_token: json.refresh_token,
      expires_at: now() + (json.expires_in ?? 3600),
      email: json.user?.email ?? email,
    };
  }

  async function refresh(current: Session): Promise<Session | null> {
    refreshing ??= (async () => {
      const result = await token("refresh_token", { refresh_token: current.refresh_token });
      if ("error" in result) {
        // Only a rejected refresh token signs the user out; 5xx/429/network blips keep the session for next time.
        if (result.status === 400 || result.status === 401) await deps.store.set(null);
        return null;
      }
      await deps.store.set(result);
      return result;
    })().finally(() => (refreshing = null));
    return refreshing;
  }

  return {
    async login(email: string, password: string): Promise<{ ok: true } | { ok: false; error: string }> {
      const result = await token("password", { email, password });
      if ("error" in result) return { ok: false, error: result.error };
      await deps.store.set(result);
      return { ok: true };
    },
    /** Creates an account. Supabase returns a session straight away unless the project requires
     *  email confirmation, in which case there is nothing to store yet. */
    async signup(
      email: string,
      password: string,
    ): Promise<{ ok: true; needsConfirmation: boolean } | { ok: false; error: string }> {
      const res = await deps
        .fetch(`${deps.supabaseUrl}/auth/v1/signup`, {
          method: "POST",
          headers: { apikey: deps.anonKey, "content-type": "application/json" },
          body: JSON.stringify({ email, password }),
        })
        .catch(() => null);
      if (!res) return { ok: false, error: NETWORK_ERROR };
      const json = await res.json().catch(() => ({}));
      if (!res.ok) return { ok: false, error: json.error_description ?? json.msg ?? "Sign-up failed" };
      if (!json.access_token) return { ok: true, needsConfirmation: true };
      await deps.store.set(toSession(json, email));
      return { ok: true, needsConfirmation: false };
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
