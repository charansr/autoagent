import { TransportProvider, useClient } from "@autoagent/shared/client";
import { Skeleton } from "@autoagent/shared/ui/base";
import { useCallback, useEffect, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AuthPage, Welcome } from "./features/auth/AuthPage";
import { Compare } from "./features/compare/Compare";
import { Dashboard } from "./features/dashboard/Dashboard";
import { Landing } from "./features/landing/Landing";
import { ListingPage } from "./features/listing/ListingPage";
import { Searches } from "./features/searches/Searches";
import { Settings } from "./features/settings/Settings";
import { Shell } from "./features/Shell";
import { useSession, webTransport } from "./lib/session";
import { useLoad } from "./lib/useLoad";

/** Signed in AND has a profile row: saving and chatting have a foreign key to it. */
function Private({ children }: { children: ReactNode }) {
  const status = useSession((s) => s.status);
  if (status === "loading") return <Skeleton label="Loading" />;
  if (status === "out") return <Navigate to="/login" replace />;
  return <ProfileGate>{children}</ProfileGate>;
}

function ProfileGate({ children }: { children: ReactNode }) {
  // Keyed: leaving the welcome form remounts the check, so it re-reads the profile it just saved
  // instead of redirecting back on the stale "User not found".
  const welcome = useLocation().pathname === "/welcome";
  return <NeedsProfile key={welcome ? "welcome" : "app"}>{children}</NeedsProfile>;
}

function NeedsProfile({ children }: { children: ReactNode }) {
  const client = useClient();
  const { pathname } = useLocation();
  const { data, failure } = useLoad(useCallback(() => client.me(), [client]));
  if (!data && !failure) return <Skeleton label="Loading" />;
  // Any other failure (API down) falls through: the page shows its own error with a retry.
  if (failure?.message === "User not found" && pathname !== "/welcome") return <Navigate to="/welcome" replace />;
  return <Shell>{children}</Shell>;
}

export function App() {
  const { status, refresh } = useSession();
  useEffect(() => {
    if (status === "loading") void refresh();
  }, [status, refresh]);

  const signedIn = status === "in";
  const page = (el: ReactNode) => <Private>{el}</Private>;
  return (
    <TransportProvider value={webTransport}>
      <Routes>
        <Route path="/" element={signedIn ? <Navigate to="/cars" replace /> : <Landing />} />
        <Route path="/login" element={signedIn ? <Navigate to="/cars" replace /> : <AuthPage mode="login" />} />
        <Route path="/signup" element={signedIn ? <Navigate to="/welcome" replace /> : <AuthPage mode="signup" />} />
        <Route path="/welcome" element={page(<Welcome />)} />
        <Route path="/cars" element={page(<Dashboard />)} />
        <Route path="/cars/:id" element={page(<ListingPage />)} />
        <Route path="/compare" element={page(<Compare />)} />
        <Route path="/searches" element={page(<Searches />)} />
        <Route path="/settings" element={page(<Settings />)} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </TransportProvider>
  );
}
