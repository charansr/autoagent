import { Button, inputClass } from "@autoagent/shared/ui/base";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useSession } from "../../lib/session";
import { ProfileForm } from "../settings/ProfileForm";
import { Wordmark } from "../Shell";

export function AuthPage({ mode }: { mode: "login" | "signup" }) {
  const signup = mode === "signup";
  const session = useSession();
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const email = String(f.get("email"));
    const password = String(f.get("password"));
    setBusy(true);
    setError(null);
    try {
      if (signup) {
        const r = await session.signup(email, password);
        if ("error" in r) setError(r.error);
        else setSent(r.needsConfirmation);
      } else {
        setError(await session.login(email, password));
      }
    } catch {
      setError("Something went wrong, please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto flex min-h-screen max-w-sm flex-col justify-center gap-4 px-4">
      <Wordmark />
      <div className="rounded border-2 border-ink bg-paper p-6">
        <h1 className="mb-4 text-2xl font-black">{signup ? "Create your account" : "Sign in"}</h1>
        {sent ? (
          <p>Check your email and open the confirmation link, then sign in.</p>
        ) : (
          <form onSubmit={(e) => void submit(e)} className="space-y-3">
            <label className="block text-sm font-bold">
              Email
              <input name="email" type="email" required autoComplete="email" className={`mt-1 font-normal ${inputClass}`} />
            </label>
            <label className="block text-sm font-bold">
              Password
              <input
                name="password"
                type="password"
                required
                minLength={6}
                autoComplete={signup ? "new-password" : "current-password"}
                className={`mt-1 font-normal ${inputClass}`}
              />
            </label>
            {error && (
              <p role="alert" className="text-sm text-bad">
                {error}
              </p>
            )}
            <Button type="submit" disabled={busy} className="w-full">
              {signup ? "Create account" : "Sign in"}
            </Button>
          </form>
        )}
      </div>
      <p className="text-sm text-muted">
        {signup ? "Already have an account? " : "New here? "}
        <Link className="font-bold text-signal underline" to={signup ? "/login" : "/signup"}>
          {signup ? "Sign in" : "Create an account"}
        </Link>
      </p>
    </div>
  );
}

export function Welcome() {
  const navigate = useNavigate();
  return (
    <div className="mx-auto max-w-md space-y-4">
      <h1 className="text-2xl font-black">Tell us how you drive</h1>
      <p className="text-muted">
        Your monthly miles and age change the fuel and insurance estimates. All three are optional.
      </p>
      <ProfileForm submitLabel="Save and continue" onSaved={() => navigate("/cars")} />
    </div>
  );
}
