// Full-stack end to end: the real web app, the real API and a real Postgres (docker compose),
// with stand-ins only for Supabase Auth, OpenAI and Apify. Free and deterministic.
import { defineConfig } from "@playwright/test";

const DATABASE_URL = process.env.E2E_DATABASE_URL ?? "postgresql://postgres:postgres@localhost:54329/autoagent";
const PY = process.env.PYTHON ?? "../.venv/bin/python";
export const apiEnv = {
  DATABASE_URL,
  SUPABASE_URL: "http://localhost:54340",
  OPENAI_API_KEY: "sk-test",
  OPENAI_BASE_URL: "http://localhost:54341/v1",
  REDIS_URL: process.env.E2E_REDIS_URL ?? "redis://localhost:63799/9", // its own database
  APIFY_TOKEN: "stub",
  APIFY_BASE_URL: "http://localhost:54341",
  CORS_ORIGINS: '["http://localhost:5175"]',
  LANGSMITH_TRACING: "false",
  LANGCHAIN_TRACING_V2: "false",
  PYTHONPATH: "..",
};

const server = (command: string, url: string, env: Record<string, string>, cwd = "..") => ({
  command,
  url,
  env,
  cwd,
  reuseExistingServer: false,
  timeout: 60_000,
});

export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  use: { baseURL: "http://localhost:5175", viewport: { width: 1280, height: 800 } },
  globalSetup: "./e2e/seed.ts",
  webServer: [
    server(`${PY.replace("../", "")} scripts/dev_auth.py`, "http://localhost:54340/auth/v1/.well-known/jwks.json", { DEV_AUTH_PORT: "54340" }),
    server(`${PY.replace("../", "")} scripts/dev_openai.py`, "http://localhost:54341/", { DEV_OPENAI_PORT: "54341" }),
    server(`${PY.replace("../", "")} -m uvicorn app.main:app --port 8010`, "http://localhost:8010/health", { ...apiEnv, PYTHONPATH: "." }),
    server(
      "npx vite --port 5175",
      "http://localhost:5175",
      {
        VITE_API_ORIGIN: "http://localhost:8010",
        VITE_SUPABASE_URL: "http://localhost:54340",
        VITE_SUPABASE_ANON_KEY: "local",
      },
      ".",
    ),
  ],
});
