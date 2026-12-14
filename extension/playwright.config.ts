import { defineConfig } from "@playwright/test";

// Hermetic e2e: real extension in real Chromium, fixtures for pages, a local stub for the API.
export default defineConfig({
  testDir: "e2e",
  testMatch: "hermetic.spec.ts",
  globalSetup: "./e2e/setup.ts",
  webServer: { command: "node e2e/stub.mjs", url: "http://localhost:8765/__requests", reuseExistingServer: true },
  workers: 1, // one shared stub => no parallel tests
  reporter: "list",
  timeout: 30_000,
});
