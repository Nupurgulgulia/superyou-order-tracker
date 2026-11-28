import { defineConfig } from "vitest/config";

// Unit tests only. Playwright end-to-end specs live in e2e/ and run with `npm run e2e`.
export default defineConfig({
  test: { include: ["src/**/*.test.ts"] },
});
