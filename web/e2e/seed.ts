import { execFileSync } from "node:child_process";
import { apiEnv } from "../playwright.config";

export default function seed() {
  execFileSync(process.env.PYTHON ?? "../.venv/bin/python", ["../scripts/seed_demo.py"], {
    env: { ...process.env, ...apiEnv },
    stdio: "inherit",
  });
}
