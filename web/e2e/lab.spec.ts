import { expect, test } from "@playwright/test";

// The Lab (docs/design/HANDOFF.md §5, motion rule 3; WT-49): previews of what shipped lately and
// what is being built next, each replaying a recording the engine made. Labelled, pausable, at
// most three loops, and the final frame under reduced motion. No request is made and no model is
// called.

test("three previews, each labelled Illustrative; the shipped ones say where they are", async ({ page }) => {
  await page.goto("/lab?mock=ok");
  await expect(page.getByRole("heading", { level: 1, name: "Lab" })).toBeVisible();
  const built = { "Ask for a written report from the page": "On each company's research page, under Write the narrative", "Start a debate from the page": "In the agent room, under Start a debate" };
  for (const [name, where] of Object.entries(built)) {
    const preview = page.getByRole("region", { name });
    await expect(preview.locator('[data-provenance="illustrative"]')).toBeVisible();
    await expect(preview).toContainText("Built");
    await expect(preview.getByRole("heading", { level: 3, name: "Where it is" })).toBeVisible();
    await expect(preview).toContainText(where);
    await expect(preview.getByRole("heading", { level: 3, name: "Before it ships" })).toHaveCount(0);
  }
  await expect(page.getByRole("region", { name: "Start a debate from the page" }).getByRole("link", { name: "agent room" }).first()).toHaveAttribute("href", "/fund/room");
  const digest = page.getByRole("region", { name: "A daily digest when the agents run on their own" });
  await expect(digest.locator('[data-provenance="illustrative"]')).toBeVisible();
  await expect(digest).toContainText("Later");
  await expect(digest.getByRole("heading", { level: 3, name: "Before it ships" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Ask for a written report from the page" })).toContainText("a recorded report about SYN0001, a synthetic company");
});

test("what else shipped is listed as built; only what isn't is still planned", async ({ page }) => {
  await page.goto("/lab?mock=ok");
  const shipped = page.getByRole("region", { name: "Also built, with nothing recorded to show here" });
  await expect(shipped.getByRole("listitem")).toHaveCount(2);
  await expect(shipped).toContainText("The pitch in words: glint pitch TICKER has Nebula write");
  await expect(shipped).toContainText("Renaming, exporting and importing saved screens, and a note on each watchlist company");
  await expect(shipped.getByRole("link", { name: "Saved" })).toHaveAttribute("href", "/saved");
  const planned = page.getByRole("region", { name: "Also planned, with nothing recorded to show yet" });
  await expect(planned.getByRole("listitem")).toHaveCount(1);
  await expect(planned).toContainText("A valuation range on the pitch");
  await expect(page.getByRole("main")).not.toContainText("the page can't ask yet");
  await expect(page.getByRole("main")).not.toContainText("Starting one is still a command");
});

test("reduced motion shows each preview's final frame, with no controls", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/lab?mock=ok");
  const report = page.getByRole("region", { name: "Ask for a written report from the page" });
  await expect(report.locator('[data-written="true"]')).toHaveCount(8);
  await expect(report).toContainText("Catalysts");
  await expect(report).toContainText("Checked: every number in these words is one of the report's 85 figures (passed on attempt 1). Cost $0.08.");
  await expect(report.getByRole("button", { name: /Pause|Play|Replay/ })).toHaveCount(0);

  const debate = page.getByRole("region", { name: "Start a debate from the page" });
  await expect(debate.getByRole("list", { name: "The debate so far" }).getByRole("listitem")).toHaveCount(6);
  await expect(debate).toContainText("Waiting for your decision.");

  const digest = page.getByRole("region", { name: "A daily digest when the agents run on their own" });
  await expect(digest).toContainText("Digest 6 of 6");
  await expect(digest).toContainText("Fund value $");
});

test("a replay starts at the ask, moves on its own while on screen, and pauses", async ({ page }) => {
  await page.goto("/lab?mock=ok");
  const report = page.getByRole("region", { name: "Ask for a written report from the page" });
  await expect(report).toContainText("Write the report for SYN0001");
  await expect(report).toContainText("Nothing is spent until you ask.");
  await expect(report.locator('[data-written="true"]')).toHaveCount(1, { timeout: 6000 });
  await report.getByRole("button", { name: "Pause" }).click();
  const held = await report.locator('[data-written="true"]').count();
  await page.waitForTimeout(3000);
  await expect(report.locator('[data-written="true"]')).toHaveCount(held);
  await expect(report.getByRole("button", { name: "Play" })).toBeVisible();
});

test("the Lab makes no API call for its samples and never touches a model route", async ({ page }) => {
  const calls: string[] = [];
  page.on("request", (r) => {
    const url = new URL(r.url());
    if (url.pathname.startsWith("/api/")) calls.push(`${r.method()} ${url.pathname}`);
  });
  await page.goto("/lab?mock=ok");
  await expect(page.getByRole("region", { name: "Start a debate from the page" }).locator('[data-provenance="illustrative"]')).toBeVisible();
  await page.waitForTimeout(1500);
  expect(calls.filter((c) => c.startsWith("POST"))).toEqual([]);
  expect(calls.filter((c) => /room|research|usage|fund/.test(c))).toEqual([]);
});
