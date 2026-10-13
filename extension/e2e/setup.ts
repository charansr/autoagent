import { execSync } from "node:child_process";

// Build the extension against the local stub (API and Supabase on one origin, so one host permission).
export default function globalSetup() {
  execSync("npx vite build --outDir dist-e2e --emptyOutDir", {
    stdio: "inherit",
    env: {
      ...process.env,
      VITE_API_ORIGIN: "http://localhost:8765",
      VITE_SUPABASE_URL: "http://localhost:8765/supabase",
      VITE_SUPABASE_ANON_KEY: "stub-anon",
      VITE_WEB_APP_URL: "http://localhost:5173",
    },
  });
}
