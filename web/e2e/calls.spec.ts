import { expect, test } from "@playwright/test";

// The call reader (docs/design/HANDOFF.md §5, WT-46): fictional calls, the stress read's figures,
// the call drawn as fog and lanes, and the transcript with the read's words marked.
// Hidden unless NEXT_PUBLIC_GLINT_CALLS=1 (WT-61): run with the flag on; no-calls.spec.ts covers it off.

test.skip(process.env.NEXT_PUBLIC_GLINT_CALLS !== "1", "the call reader is hidden: no-calls.spec.ts covers it");

const CALL = "/calls/fict-03-2026q3?mock=ok";

test("Calls lists the fictional companies, labelled, and opens a call", async ({ page }) => {
  await page.goto("/calls?mock=ok");
  await expect(page.getByRole("heading", { level: 1, name: "Calls" })).toBeVisible();
  await expect(page.getByRole("main").locator('[data-provenance="fictional"]')).toBeVisible();
  const company = page.getByRole("main").getByRole("listitem").filter({ has: page.getByRole("heading", { name: "Tessaly Robotics" }) });
  await expect(company.getByRole("link", { name: /^Q\d \d{4}$/ })).toHaveCount(8);
  await company.getByRole("link", { name: "Q3 2026" }).click();
  await expect(page).toHaveURL(/\/calls\/fict-03-2026q3/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Tessaly Robotics, Q3 2026");
});

test("the read shows the API's figures with their units and the comparison to earlier calls", async ({ page }) => {
  await page.goto(CALL);
  const read = page.getByRole("region", { name: "The read" });
  const hedging = read.getByRole("region", { name: "Hedging in answers" });
  await expect(hedging).toContainText("9.4");
  await expect(hedging).toContainText("hedging words per 1,000 words from management, in Q&A");
  await expect(hedging).toContainText("In prepared remarks: 4.3");
  await expect(hedging).toContainText("Higher than 86% of its 7 earlier calls.");
  await expect(read.getByRole("region", { name: "Answers against the script" })).toContainText("+5.1");
  await expect(read.getByRole("region", { name: "Net tone in answers" })).toContainText("+3.1");
  // No labels in this build: missing, with the reason, never a zero.
  const unanswered = read.getByRole("region", { name: "Questions not answered" });
  await expect(unanswered).toContainText("—");
  await expect(unanswered).toContainText("Not classified in this build.");
  await expect(unanswered).not.toContainText("0.0%");
  await expect(read).toContainText("The fund's agents never see this read.");
});

test("an early call says why there is no comparison yet", async ({ page }) => {
  await page.goto("/calls/fict-03-2024q4?mock=ok");
  const hedging = page.getByRole("region", { name: "The read" }).getByRole("region", { name: "Hedging in answers" });
  await expect(hedging).toContainText(/Against its earlier calls:\s*—/);
});

test("the fog has one wisp per marked word, and the picker changes both the fog and the transcript", async ({ page }) => {
  await page.goto(CALL);
  const fog = page.locator("[data-fog]");
  await expect(fog).toHaveAttribute("data-fog", "hedging");
  const transcript = page.getByRole("region", { name: "Transcript" });
  await expect(transcript.locator("mark")).toHaveCount(6);
  await expect(fog).toHaveAttribute("data-wisps", "6");
  await expect(transcript.locator("mark").first()).toHaveText("Probably");

  await page.getByRole("radiogroup", { name: "Words to mark" }).getByRole("radio", { name: "Positive" }).click();
  await expect(fog).toHaveAttribute("data-fog", "positive");
  const marks = await transcript.locator("mark").count();
  expect(marks).toBeGreaterThan(6);
  await expect(fog).toHaveAttribute("data-wisps", String(marks));
});

test("a question links to its turn in the transcript; everything is labelled fictional", async ({ page }) => {
  await page.goto(CALL);
  const questions = page.getByRole("region", { name: "Where it was said" }).getByRole("list").last();
  await expect(questions.getByRole("listitem")).toHaveCount(7);
  await questions.getByRole("link", { name: /Ronan Tilsey/ }).first().click();
  await expect(page).toHaveURL(/#turn-6$/);
  await expect(page.locator("#turn-6")).toContainText("Question 1");
  await expect(page.locator("#turn-6")).toBeInViewport();
  await expect(page.getByRole("main").locator('[data-provenance="fictional"]')).toHaveCount(2);
});

test("the company list switches calls; an unknown call says so", async ({ page }) => {
  await page.goto(CALL);
  const nav = page.getByRole("navigation", { name: "Calls" });
  await expect(nav.getByRole("link", { name: "Q3 2026" })).toHaveAttribute("aria-current", "page");
  await nav.getByRole("link", { name: "Brantholt Foods" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Brantholt Foods");

  await page.goto("/calls/nope-2026q3?mock=ok");
  await expect(page.getByRole("main").getByRole("alert")).toContainText("There is no call with the id nope-2026q3 in this build.");
  await expect(page.getByRole("link", { name: "See every call" })).toHaveAttribute("href", "/calls");
});

test("phones: the reader fits without sideways scroll", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(CALL);
  await expect(page.locator("[data-fog]")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

// Principle 13: fictional transcripts are about fictional companies and can never be attached to
// a real one. No company page shows a fictional company, call or label; a real ticker in a call
// id is refused with the API's reason.
const FICTIONAL_NAMES = ["Brantholt Foods", "Corvane Logistics", "Druvale Semiconductor", "Halvenmark Software", "Kestavon Power", "Lunquist Materials", "Ostrowen Health", "Pyrrhan Waterworks", "Quillmere Instruments", "Sorrelby Kitchens", "Tessaly Robotics", "Velmora Apparel"];

for (const path of ["/screener/SYN0001", "/research/SYN0001", "/research/AAPL/filing", "/research/AAPL"]) {
  test(`fictional content never renders on a company's page: ${path}`, async ({ page }) => {
    await page.goto(`${path}?mock=ok`);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    const text = await page.getByRole("main").innerText();
    for (const name of FICTIONAL_NAMES) expect(text, name).not.toContain(name);
    expect(text).not.toMatch(/\bfictional\b/i);
    expect(text).not.toMatch(/fict-\d{2}/);
    await expect(page.locator('a[href^="/calls/fict-"]')).toHaveCount(0);
  });
}

test("a real company's ticker can't open a call: the reader says real companies have none", async ({ page }) => {
  await page.goto("/calls/AAPL-2026q3?mock=ok");
  const alert = page.getByRole("main").getByRole("alert");
  await expect(alert).toContainText("There is no call with the id AAPL-2026q3 in this build.");
  await expect(alert).toContainText("Glint has only fictional calls (ids like fict-03-2026q3), and real companies have none.");
  await expect(page.getByRole("main")).not.toContainText("Apple");
});
