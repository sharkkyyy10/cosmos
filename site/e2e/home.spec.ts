import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

async function ready(page: Page): Promise<void> {
  await page.goto("/");
  await expect(page.getByTestId("energy")).not.toHaveText("…");
}

test("home page loads with no console errors and no failed requests", async ({ page }) => {
  const errors: string[] = [];
  const failed: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("requestfailed", (r) => failed.push(r.url()));
  page.on("response", (r) => {
    if (r.status() >= 400) failed.push(`${r.status()} ${r.url()}`);
  });
  await ready(page);
  await page.waitForLoadState("networkidle");
  expect(errors).toEqual([]);
  expect(failed).toEqual([]);
});

test("title starts with Cosmos", async ({ page }) => {
  await page.goto("/");
  expect(await page.title()).toMatch(/^Cosmos/);
});

test("dragging a file into another module changes the E readout", async ({ page }) => {
  await ready(page);
  const energy = page.getByTestId("energy");
  const before = await energy.getAttribute("data-bits");
  await page.locator("#orrery-svg").scrollIntoViewIfNeeded();
  const file = page.getByTestId("file-0");
  const box = await file.boundingBox();
  const target = await page.locator("[data-module] circle.body").last().boundingBox();
  if (!box || !target) throw new Error("orrery not laid out");
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(target.x + target.width / 2, target.y + target.height / 2, { steps: 8 });
  await page.mouse.up();
  await expect(page.getByTestId("moved")).toHaveText("1");
  await expect(energy).toHaveAttribute("data-engine", "wasm");
  expect(await energy.getAttribute("data-bits")).not.toBe(before);
});

test("axe reports no serious or critical violations", async ({ page }) => {
  await ready(page);
  const results = await new AxeBuilder({ page }).analyze();
  const bad = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(bad.map((v) => v.id)).toEqual([]);
});

test("reduced motion turns autoplaying animation off", async ({ browser }) => {
  const ctx = await browser.newContext({ reducedMotion: "reduce" });
  const page = await ctx.newPage();
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("data-motion", "off");
  await ctx.close();
});
