import { expect, type Page, test } from "@playwright/test";

async function ready(page: Page): Promise<void> {
  await page.goto("/");
  await expect(page.getByTestId("energy")).not.toHaveText("…");
}

test("the Orrery updates the debt ratio and the holes when the proposal is applied", async ({ page }) => {
  await ready(page);
  const debt = page.getByTestId("debt");
  await expect(debt).toContainText("x the floor");
  const before = await debt.getAttribute("data-value");
  const energyBefore = await page.getByTestId("energy").getAttribute("data-bits");
  await page.getByTestId("proposal").click();
  await expect(debt).not.toHaveAttribute("data-value", before ?? "");
  expect(await page.getByTestId("energy").getAttribute("data-bits")).not.toBe(energyBefore);
  await page.getByTestId("reset").click();
  await expect(debt).toHaveAttribute("data-value", before ?? "");
  await expect(page.getByTestId("holes")).toContainText("ring");
});

test("the Atlas renders a corpus repository and switches repositories", async ({ page }) => {
  await ready(page);
  const select = page.getByTestId("atlas-repo");
  expect(await select.locator("option").count()).toBeGreaterThanOrEqual(13);
  await expect(page.getByTestId("atlas-hubble").locator("svg")).toBeVisible();
  await expect(page.getByTestId("atlas-limit")).toContainText("the floor");
  await select.selectOption("synth-7");
  await expect(page.getByTestId("atlas-root")).toHaveAttribute("data-repo", "synth-7");
  await expect(page.getByTestId("hole-caption").first()).toContainText("core/codec.py");
  await expect(page.getByTestId("temperature-chart")).toBeVisible();
});

test("results show the MBB chart, every verdict and the unification test", async ({ page }) => {
  await ready(page);
  await expect(page.getByTestId("mbb-chart")).toBeVisible();
  const verdicts = page.getByTestId("verdicts");
  await expect(verdicts.locator("tbody tr")).toHaveCount(10);
  await expect(page.getByTestId("unification").locator("tbody tr")).toHaveCount(5);
  await expect(page.getByTestId("ledger")).toBeVisible();
  await expect(page.getByTestId("certificates")).toContainText("windtunnel");
});

test("Seismograph and Visa results come from the Constellation run", async ({ page }) => {
  await ready(page);
  await expect(page.getByTestId("findings").locator("tbody tr")).toHaveCount(3);
  await expect(page.getByTestId("visas")).toContainText("denied");
  await expect(page.getByTestId("prior-art")).toContainText("NonDex");
});

test("the page fits a 360 px wide screen without horizontal scrolling", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 360, height: 740 } });
  const page = await ctx.newPage();
  await page.goto("/");
  await expect(page.getByTestId("energy")).not.toHaveText("…");
  await expect(page.getByTestId("mbb-chart")).toBeVisible();
  await expect(page.getByTestId("atlas-hubble")).toBeVisible();
  await page.waitForLoadState("networkidle");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await ctx.close();
});
