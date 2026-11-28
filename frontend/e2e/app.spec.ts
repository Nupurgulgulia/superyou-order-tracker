import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));

// End-to-end checks against the built app and a fresh copy of the SYNTHETIC
// demo database (see e2e/server.mjs). Tests run in order; the review test
// changes one tag in that copy.

const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2, minimumFractionDigits: 0 });
const rupees = (paise: number) => inr.format(paise / 100);
const toPaise = (text: string) => Math.round(Number(text.replace(/[^\d.]/g, "")) * 100);

async function api<T>(page: Page, path: string): Promise<T> {
  const res = await page.request.get(`/api${path}`);
  expect(res.ok()).toBeTruthy();
  return res.json();
}

test.describe.configure({ mode: "serial" });

test("Week screen figures equal the API and the bridge balances", async ({ page }) => {
  const bridge = await api<any>(page, "/bridge");
  await page.goto("/#/week");
  await expect(page.getByRole("status").filter({ hasText: "Bridge balances: yes" })).toBeVisible();
  for (const [title, key] of [["PO value raised", "raised"], ["Accepted value", "accepted"], ["Pending value", "pending"], ["Lost value", "lost"]]) {
    const card = page.getByRole("button", { name: new RegExp(title, "i") });
    await expect(card).toContainText(rupees(bridge.totals[key]));
  }
  await expect(page.getByText("Value at risk today").first()).toBeVisible();
  await expect(page.getByText(rupees(bridge.value_at_risk.value_paise)).first()).toBeVisible();
});

test("each headline figure opens a PO list that sums to the figure", async ({ page }) => {
  const bridge = await api<any>(page, "/bridge");
  await page.goto("/#/week");
  for (const [title, key] of [["PO value raised", "raised"], ["Accepted value", "accepted"], ["Pending value", "pending"], ["Lost value", "lost"]]) {
    await page.getByRole("button", { name: new RegExp(title, "i") }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText(`${rupees(bridge.totals[key])} across`);
    const rows = dialog.locator("table > tbody > tr").filter({ has: page.locator('a[href^="#/order/"]') });
    const values = await rows.locator("td:nth-child(4)").allInnerTexts();
    expect(values.length).toBeGreaterThan(0);
    expect(values.reduce((s, v) => s + toPaise(v), 0)).toBe(bridge.totals[key]);
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
  }
});

test("Order screen shows status path, lines, remarks, risk flag and evidence", async ({ page }) => {
  const risk = await api<any>(page, "/risk");
  const item = risk.items[0];
  await page.goto(`/#/order/${encodeURIComponent(item.po_id)}`);
  await expect(page.getByRole("heading", { name: item.po_id })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Status path" })).toBeVisible();
  for (const stage of ["Manufacturer dispatched", "PO received", "Dispatched", "GRN issued"]) {
    await expect(page.locator("ol").getByText(stage, { exact: true }).first()).toBeVisible();
  }
  await expect(page.getByRole("heading", { name: "Lines" })).toBeVisible();
  await expect(page.locator("table thead th").filter({ hasText: /^Ordered$/ }).first()).toBeVisible();
  await expect(page.locator("table thead th").filter({ hasText: /^Lost ₹$/ }).first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Remarks" })).toBeVisible();
  const flags = page.getByRole("region", { name: "Risk flags" });
  await expect(flags).toContainText("Needs action");
  await expect(flags).toContainText(item.flags[0].evidence);
});

test("At risk screen lists open lines ordered by value at risk", async ({ page }) => {
  const risk = await api<any>(page, "/risk");
  await page.goto("/#/risk");
  await expect(page.getByText(rupees(risk.value_at_risk_paise)).first()).toBeVisible();
  const values = (await page.locator("table > tbody > tr > td:nth-child(7)").allInnerTexts()).map(toPaise);
  expect(values.length).toBe(risk.items.length);
  for (let i = 1; i < values.length; i++) expect(values[i]).toBeLessThanOrEqual(values[i - 1]);
});

test("Cause screen totals equal the Week screen's lost value", async ({ page }) => {
  const bridge = await api<any>(page, "/bridge");
  await page.goto("/#/cause");
  await expect(page.getByRole("status").filter({ hasText: "Cause totals balance: yes" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Lost value explained/ })).toContainText(rupees(bridge.totals.lost));
  await expect(page.getByRole("heading", { name: "Lost value by owner" })).toBeVisible();
});

test("a review action changes a tag and updates the accuracy report", async ({ page }) => {
  const gold = new Map(readFileSync(resolve(HERE, "..", "..", "data", "e2e", "gold.csv"), "utf-8")
    .trim().split(/\r?\n/).slice(1).map((l) => l.split(",")).map((c) => [c[0], { owner: c[3], reason: c[4] }]));
  const before = await api<any>(page, "/accuracy");
  const queue = await api<any>(page, "/review-queue");
  const first = queue.items[0];
  const truth = gold.get(first.component_id)!;
  expect(truth).toBeTruthy();
  const wasWrong = first.owner !== truth.owner || first.reason !== truth.reason;

  await page.goto("/#/cause");
  await page.getByRole("tab", { name: "Review" }).click();
  await expect(page.getByRole("status").filter({ hasText: `${queue.reviewed} of ${queue.total} reviewed` })).toBeVisible();
  await page.getByLabel("Owner").selectOption(truth.owner);
  await page.getByLabel("Reason").selectOption(truth.reason);
  await page.getByRole("button", { name: /Save change/ }).click();
  await expect(page.getByRole("status").filter({ hasText: `${queue.reviewed + 1} of ${queue.total} reviewed` })).toBeVisible();

  const after = await api<any>(page, "/accuracy");
  expect(after.correct).toBe(before.correct + (wasWrong ? 1 : 0));
  expect(after.by_method.find((m: any) => m.method === "human")?.n).toBe(1);
  await page.getByRole("tab", { name: "Accuracy" }).click();
  await expect(page.locator("table").getByRole("cell", { name: "human", exact: true })).toBeVisible();
});

test("Data Quality lists the planted issues", async ({ page }) => {
  await page.goto("/#/quality");
  for (const check of ["total_mismatch", "unmapped_column", "missing_date"]) {
    await expect(page.getByRole("cell", { name: check }).first()).toBeVisible();
  }
});

test("the synthetic badge is visible on every screen", async ({ page }) => {
  const po = (await api<any>(page, "/pos?limit=1"))[0].po_id;
  for (const route of ["#/week", `#/order/${po}`, "#/risk", "#/cause", "#/quality"]) {
    await page.goto(`/${route}`);
    await expect(page.getByRole("note").filter({ hasText: /Synthetic demo data/i })).toBeVisible();
  }
});

test("keyboard navigation reaches the main controls", async ({ page }) => {
  await page.goto("/#/week");
  await expect(page.getByRole("button", { name: /PO value raised/ })).toBeVisible();
  const seen: string[] = [];
  for (let i = 0; i < 30; i++) {
    await page.keyboard.press("Tab");
    seen.push(await page.evaluate(() => (document.activeElement as HTMLElement | null)?.innerText?.trim() ?? ""));
  }
  for (const name of ["Skip to content", "Week", "Order", "At risk", "Cause", "Data quality", "Week by PO date", "SuperYou dispatching warehouse"]) {
    expect(seen, `focus should reach "${name}"`).toContain(name);
  }
  await page.getByRole("link", { name: "Cause" }).focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/#\/cause/);
});
