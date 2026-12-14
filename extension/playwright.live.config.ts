import { defineConfig } from "@playwright/test";
import { readFileSync } from "node:fs";

// Test-user credentials live in the gitignored .env.e2e (E2E_EMAIL / E2E_PASSWORD).
// (process.loadEnvFile needs Node 21.7+; parse by hand to stay portable.)
try {
  for (const line of readFileSync(".env.e2e", "utf8").split("\n")) {
    const m = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$/);
    if (m && !(m[1]! in process.env)) process.env[m[1]!] = m[2];
  }
} catch {
  /* no file: the spec skips with a message */
}

// Live e2e: the real extension build (extension/.env) against the real API and real sites.
// Costs a few cents of OpenAI per run, and real sites can bot-block or change, so it is on demand only.
export default defineConfig({
  testDir: "e2e",
  testMatch: "live.spec.ts",
  globalSetup: "./e2e/setup-live.ts",
  workers: 1,
  reporter: "list",
  timeout: 150_000,
});
