import { defineConfig } from "@playwright/test";

/** Runs against a platform that is already up. Set E2E_BASE_URL and CHROME_PATH to change the target. */
export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  expect: { timeout: 20_000 },
  fullyParallel: true,
  workers: 3,
  retries: 0,
  reporter: "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    viewport: { width: 1360, height: 900 },
    trace: "retain-on-failure",
    launchOptions: { executablePath: process.env.CHROME_PATH, args: ["--no-sandbox"] },
  },
});
