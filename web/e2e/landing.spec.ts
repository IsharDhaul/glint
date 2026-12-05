import { expect, test } from "@playwright/test";

// The home page at "/": a short intro, then one section per feature with its name, one sentence
// and the way into it. The screener lives at /screener.

const FEATURES: [name: string, link: string | null, href: string | null][] = [
  ["Screener", "Open the screener", "/screener"],
  ["Research", null, null], // opens search: a company page needs a ticker
  ["Presets", "Browse presets", "/presets"],
  ["Metrics", "Read the dictionary", "/metrics"],
  ["About", "How Glint works", "/about"],
  ["Calls", "Calls page", "/calls"],
  ["Pitches", "Pitches page", "/pitches"],
  ["Paper fund", "Paper fund page", "/fund"],
  ["Agent room", "Agent room page", "/room"],
  ["Saved screens", "Saved screens page", "/saved"],
];

test("home introduces Glint and gives every feature a section and a way in", async ({ page }) => {
  await page.goto("/?mock=ok");
  await expect(page).toHaveURL(/\/\?mock=ok$/); // no redirect without a screener param
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Fundamentals you can trace to the filing");
  await expect(page.getByTestId("synthetic-banner")).toBeVisible();
  for (const [name, link, href] of FEATURES) {
    const section = page.getByRole("region", { name, exact: true });
    await expect(section, name).toBeVisible();
    await expect(section.getByRole("paragraph")).not.toBeEmpty();
    if (link && href) await expect(section.getByRole("link", { name: link })).toHaveAttribute("href", href);
  }
});

test("the home page's actions open the screener and the company search", async ({ page }) => {
  await page.goto("/?mock=ok");
  await page.getByRole("region", { name: "Research", exact: true }).getByRole("button", { name: "Find a company" }).click();
  await expect(page.getByRole("dialog", { name: "Search and commands" })).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("main").getByRole("link", { name: "Open the screener" }).first().click();
  await expect(page).toHaveURL(/\/screener/);
  await expect(page.locator("tbody tr[data-index]").first()).toBeVisible();
});
