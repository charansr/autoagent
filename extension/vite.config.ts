/// <reference types="vitest/config" />
import { crx } from "@crxjs/vite-plugin";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import manifest from "./manifest.config";

export default defineConfig({
  plugins: [react(), crx({ manifest })],
  // The content script registers the font from bytes (see content/index.tsx), so it must be a
  // data URL in the bundle rather than a separate file the listing page would have to fetch.
  build: { assetsInlineLimit: (file) => (file.endsWith(".woff2") ? true : undefined) },
  // CRXJS serves dev assets from this port; pin it so the extension's CSP allows it.
  server: { port: 5174, strictPort: true, cors: { origin: /chrome-extension:\/\// } },
  resolve: { alias: { "@api-types": new URL("../packages/api-types/api.ts", import.meta.url).pathname } },
  test: { exclude: ["e2e/**", "node_modules/**"], environment: "jsdom", globals: true, setupFiles: ["./test/setup.ts"] },
});
