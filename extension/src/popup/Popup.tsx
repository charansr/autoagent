import type { components } from "@api-types";
import { useEffect, useState } from "react";
import { api, send, type AuthState } from "../messaging";
import { Button, buttonClass, inputClass } from "@autoagent/shared/ui/base";

const WEB_APP = import.meta.env.VITE_WEB_APP_URL;

export function Popup() {
  const [auth, setAuth] = useState<AuthState | null>(null);
  const [quota, setQuota] = useState<components["schemas"]["QuotaResponse"] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    const state = await send<AuthState>({ type: "auth_state" });
    setAuth(state);
    if (state.signedIn) {
      const q = await api<components["schemas"]["QuotaResponse"]>("GET", "/api/v1/quota");
      setQuota(q.ok ? q.data : null);
    }
  }
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- fetch-on-mount; setState only runs after awaits
    void refresh();
  }, []);

  async function login(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const r = await send<{ ok: true } | { ok: false; error: string }>({
      type: "login", email: String(f.get("email")), password: String(f.get("password")),
    }); // fmt: skip
    setError(r.ok ? null : r.error);
    if (r.ok) await refresh();
  }

  async function logout() {
    await send({ type: "logout" });
    setQuota(null);
    await refresh();
  }

  if (!auth) return <p className="p-4 text-sm text-muted">Loading…</p>;
  return (
    <main className="space-y-3 bg-paper p-4 font-sans text-sm text-ink">
      <h1 className="border-b-2 border-ink pb-2 text-lg font-black">AutoAgent</h1>
      {auth.signedIn ? (
        <>
          <p>Signed in as {auth.email}</p>
          {quota && (
            <p>
              {quota.analyze_remaining} of {quota.analyze_limit} analyses left this hour
            </p>
          )}
          <div className="flex gap-2">
            <a className={buttonClass("secondary")} href={WEB_APP} target="_blank" rel="noreferrer">
              Open web app
            </a>
            <Button onClick={() => void logout()}>Log out</Button>
          </div>
        </>
      ) : (
        <form onSubmit={(e) => void login(e)} className="space-y-2">
          <input name="email" type="email" required aria-label="Email" placeholder="Email" className={inputClass} />
          <input name="password" type="password" required aria-label="Password" placeholder="Password" className={inputClass} />
          {error && <p role="alert" className="text-bad">{error}</p>}
          <Button type="submit">Log in</Button>
          <p className="text-xs text-muted">
            New here? <a className="text-signal underline" href={WEB_APP} target="_blank" rel="noreferrer">Create an account in the web app</a>.
          </p>
        </form>
      )}
    </main>
  );
}
