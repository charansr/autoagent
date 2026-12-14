import type { ReactNode } from "react";
import { Link, NavLink } from "react-router-dom";
import { useSession } from "../lib/session";

export function Wordmark({ to = "/" }: { to?: string }) {
  return (
    <Link to={to} className="text-xl font-black tracking-tight focus-visible:outline focus-visible:outline-2 focus-visible:outline-current">
      AutoAgent
    </Link>
  );
}

const NAV = [
  ["/cars", "Saved cars"],
  ["/searches", "Searches"],
  ["/settings", "Settings"],
] as const;

export function Shell({ children }: { children: ReactNode }) {
  const logout = useSession((s) => s.logout);
  return (
    <div className="min-h-screen">
      <header className="bg-ink text-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-1 px-4 py-3">
          <Wordmark to="/cars" />
          <nav className="flex flex-1 gap-4 text-sm font-bold">
            {NAV.map(([to, label]) => (
              <NavLink
                key={to}
                to={to}
                className={({ isActive }) =>
                  `border-b-2 py-1 ${isActive ? "border-white" : "border-transparent text-white/70 hover:text-white"}`
                }
              >
                {label}
              </NavLink>
            ))}
          </nav>
          <button className="text-sm font-bold text-white/70 hover:text-white" onClick={() => void logout()}>
            Sign out
          </button>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">{children}</main>
    </div>
  );
}
