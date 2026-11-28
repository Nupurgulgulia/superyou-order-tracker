import { defineConfig, devices } from "@playwright/test";

// End-to-end tests against the built app and a fresh copy of the synthetic
// demo database. Build first: npm run build. Screenshots: SCREENSHOTS=1.
export default defineConfig({
  testDir: "e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  reporter: [["list"]],
  use: { baseURL: "http://127.0.0.1:8123", trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: "node e2e/server.mjs",
    url: "http://127.0.0.1:8123/api/meta",
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
