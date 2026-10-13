import { execSync } from "node:child_process";

export default function globalSetup() {
  // No env overrides: vite reads extension/.env, so this is exactly what you load by hand.
  execSync("npx vite build --outDir dist-live --emptyOutDir", { stdio: "inherit" });
}
