import { expect, test } from "@playwright/test";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

// Screenshots of every screen at desktop and tablet width (synthetic data).
// Run on demand:  SCREENSHOTS=1 npx playwright test screenshots
const OUT = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..", "docs", "screenshots");
const SIZES = { desktop: { width: 1280, height: 800 }, tablet: { width: 768, height: 1024 } };

test.skip(!process.env.SCREENSHOTS, "set SCREENSHOTS=1 to capture screenshots");

test("capture every screen at desktop and tablet width", async ({ page }) => {
  const risk = await (await page.request.get("/api/risk")).json();
  const po = risk.items[0].po_id;
  const screens: [string, string, (() => Promise<void>)?][] = [
    ["week", "#/week"],
    ["order", `#/order/${po}`],
    ["at-risk", "#/risk"],
    ["cause", "#/cause"],
    ["cause-review", "#/cause", async () => { await page.getByRole("tab", { name: "Review" }).click(); }],
    ["cause-accuracy", "#/cause", async () => { await page.getByRole("tab", { name: "Accuracy" }).click(); }],
    ["data-quality", "#/quality"],
  ];
  for (const [label, size] of Object.entries(SIZES)) {
    await page.setViewportSize(size);
    for (const [name, route, act] of screens) {
      await page.goto(`/${route}`);
      await expect(page.getByRole("note").filter({ hasText: /Synthetic demo data/i })).toBeVisible();
      if (act) await act();
      await page.waitForTimeout(800); // let charts finish animating
      // Overflow check: nothing may scroll the page sideways.
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflow, `${name} at ${label} scrolls sideways by ${overflow}px`).toBeLessThanOrEqual(1);
      await page.screenshot({ path: `${OUT}/${name}-${label}.png`, fullPage: true });
    }
  }
});
