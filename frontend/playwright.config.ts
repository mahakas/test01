import { defineConfig } from "@playwright/test";

/**
 * Visual QA config (Phase F — browser screenshots for the UI unification).
 * The suite expects a running stack: backend :8090 + frontend :3000
 * (see .github/workflows/visual-qa.yml).
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 240_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"], ["json", { outputFile: "e2e-results/results.json" }]],
  outputDir: "e2e-results",
  use: {
    baseURL: process.env.QA_BASE_URL ?? "http://127.0.0.1:3000",
    locale: "fa-IR",
    timezoneId: "Asia/Tehran",
    screenshot: "off",
    video: "off",
    trace: "off",
  },
});
