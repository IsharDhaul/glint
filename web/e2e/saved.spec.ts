import { expect, test } from "@playwright/test";

// Saved screens and watchlists (docs/design/HANDOFF.md §5, WT-51). Mock mode starts from the
// engine's sample (web/mocks/saved.json): three presets saved and run on four builds. Every run,
// count and reason is the engine's; the page only lays them out.

test("screens list what changed, and the trail shows each run with who joined and left", async ({ page }) => {
  await page.goto("/saved?mock=ok");
  await expect(page.getByRole("heading", { level: 1, name: "Saved screens" })).toBeVisible();
  const screens = page.getByRole("list", { name: "Saved screens" }).getByRole("listitem");
  await expect(screens).toHaveCount(3);
  await expect(screens.first()).toContainText("Quality compounders");
  await expect(screens.first()).toContainText("ROIC ≥ 15.0%");
  await expect(screens.first()).toContainText("+2 −1 since the last build");
  await expect(screens.first().getByRole("button")).toHaveAttribute("aria-current", "true");

  const runs = page.getByRole("list", { name: "Quality compounders: runs, newest first" }).getByRole("listitem");
  await expect(runs).toHaveCount(4);
  await expect(runs.first()).toContainText("2026-01-02");
  await expect(runs.first()).toContainText("123 companies");
  await expect(runs.first()).toContainText("In: SYN0127, SYN0186");
  await expect(runs.first()).toContainText("Out: SYN0014");
  await expect(runs.first().getByRole("link", { name: "SYN0127" })).toHaveAttribute("href", "/screener/SYN0127");
  await expect(runs.last()).toContainText("First run");

  const why = page.getByRole("list", { name: "Why the latest run changed" }).getByRole("listitem");
  await expect(why).toHaveCount(3);
  await expect(why.last()).toHaveText("SYN0014 left: Revenue CAGR (3y) went from 9.0% to 5.1%. The filter is Revenue CAGR (3y) ≥ 8.0%.");
});

test("another screen opens its own trail, and Open goes to the screener with its filters", async ({ page }) => {
  await page.goto("/saved?mock=ok");
  await page.getByRole("list", { name: "Saved screens" }).getByRole("button", { name: /Cash-rich small caps/ }).click();
  await expect(page.getByRole("heading", { level: 2, name: "Cash-rich small caps, run by run" })).toBeVisible();
  await expect(page.getByRole("list", { name: "Cash-rich small caps: runs, newest first" }).getByRole("listitem")).toHaveCount(4);
  await page.getByRole("link", { name: "Open in the screener" }).click();
  await expect(page).toHaveURL(/\/screener\?s=/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Cash-rich small caps");
});

test("a watchlist shows its companies; one can be added by ticker and removed; an unknown ticker is refused", async ({ page }) => {
  await page.goto("/saved?mock=ok");
  await page.getByRole("list", { name: "Watchlists" }).getByRole("button", { name: /Fund candidates/ }).click();
  const items = page.getByRole("list", { name: "Fund candidates: companies" }).getByRole("listitem");
  await expect(items).toHaveCount(5);
  await expect(items.first().getByRole("link", { name: "SYN0001" })).toHaveAttribute("href", "/screener/SYN0001");

  const field = page.getByLabel("Add a company by ticker");
  await field.fill("NOPE");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(items).toHaveCount(5);

  await field.fill("syn0020");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(items).toHaveCount(6);
  await expect(items.last()).toContainText("SYN0020");
  await page.getByRole("button", { name: "Remove SYN0020 from Fund candidates" }).click();
  await expect(items).toHaveCount(5);
});

test("a new watchlist is made and opened", async ({ page }) => {
  await page.goto("/saved?mock=ok");
  await page.getByRole("button", { name: "New watchlist" }).click();
  await page.getByRole("dialog").getByLabel("Name").fill("Banks to read");
  await page.getByRole("button", { name: "Create watchlist" }).click();
  await expect(page.getByRole("list", { name: "Watchlists" }).getByRole("listitem")).toHaveCount(3);
  await expect(page.getByRole("heading", { level: 2, name: "Banks to read" })).toBeVisible();
  await expect(page.getByText("No companies on this list yet.")).toBeVisible();
});

test("deleting a screen needs its exact name", async ({ page }) => {
  await page.goto("/saved?mock=ok");
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  const dialog = page.getByRole("dialog");
  const confirm = dialog.getByRole("button", { name: "Delete screen" });
  await expect(confirm).toBeDisabled();
  await dialog.getByLabel("Screen name").fill("quality compounders");
  await expect(confirm).toBeDisabled();
  await dialog.getByLabel("Screen name").fill("Quality compounders");
  await confirm.click();
  await expect(page.getByRole("list", { name: "Saved screens" }).getByRole("listitem")).toHaveCount(2);
  await expect(page.getByRole("heading", { level: 2, name: "Dilution watch (red flags), run by run" })).toBeVisible();
});

test("the screener saves the screen on the page, and it shows up under Saved", async ({ page }) => {
  await page.goto("/screener?mock=ok");
  await page.getByRole("button", { name: "Save this screen" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill("My first screen");
  await dialog.getByRole("button", { name: "Save screen" }).click();
  await expect(dialog).toBeHidden();
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Library" }).click();
  await page.getByRole("link", { name: /Saved/ }).first().click();
  const screens = page.getByRole("list", { name: "Saved screens" }).getByRole("listitem");
  await expect(screens).toHaveCount(4);
  await expect(screens.last()).toContainText("My first screen");
  await expect(screens.last()).toContainText("first run");
});

test("a screen and a watchlist are renamed; a note is added to a company and cleared", async ({ page }) => {
  await page.goto("/saved?mock=ok");
  await page.getByRole("button", { name: "Rename", exact: true }).click();
  let dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("button", { name: "Rename" })).toBeDisabled(); // same name: nothing to do
  await dialog.getByLabel("Name").fill("Compounders I trust");
  await dialog.getByRole("button", { name: "Rename" }).click();
  await expect(page.getByRole("heading", { level: 2, name: "Compounders I trust, run by run" })).toBeVisible();
  // Renaming keeps the runs: the trail is still the engine's four.
  await expect(page.getByRole("list", { name: "Compounders I trust: runs, newest first" }).getByRole("listitem")).toHaveCount(4);

  await page.getByRole("list", { name: "Watchlists" }).getByRole("button", { name: /Waiting for a better price/ }).click();
  await page.getByRole("button", { name: "Rename", exact: true }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill("Too dear for now");
  await dialog.getByRole("button", { name: "Rename" }).click();
  await expect(page.getByRole("heading", { level: 2, name: "Too dear for now" })).toBeVisible();

  const first = page.getByRole("list", { name: "Too dear for now: companies" }).getByRole("listitem").first();
  await first.getByRole("button", { name: /Add a note to/ }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByLabel("Note").fill("Wait for the next annual report.");
  await dialog.getByRole("button", { name: "Save note" }).click();
  await expect(first).toContainText("Wait for the next annual report.");
  await first.getByRole("button", { name: /Edit the note on/ }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByLabel("Note").fill("");
  await dialog.getByRole("button", { name: "Save note" }).click();
  await expect(first).not.toContainText("Wait for the next annual report.");
});

test("deleting a watchlist needs its exact name", async ({ page }) => {
  await page.goto("/saved?mock=ok");
  await page.getByRole("list", { name: "Watchlists" }).getByRole("button", { name: /Fund candidates/ }).click();
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  const dialog = page.getByRole("dialog");
  const confirm = dialog.getByRole("button", { name: "Delete watchlist" });
  await expect(confirm).toBeDisabled();
  await dialog.getByLabel("Watchlist name").fill("Fund candidates");
  await confirm.click();
  await expect(page.getByRole("list", { name: "Watchlists" }).getByRole("listitem")).toHaveCount(1);
});

test("screens export to a file that imports back as new screens", async ({ page }) => {
  await page.goto("/saved?mock=ok");
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export screens" }).click()]);
  expect(download.suggestedFilename()).toBe("glint-saved-screens.json");
  const file = await download.path();
  const body = JSON.parse(await (await import("node:fs/promises")).readFile(file, "utf8")) as { format: string; screens: { name: string }[] };
  expect(body.format).toBe("glint.saved-screens");
  expect(body.screens.map((s) => s.name)).toEqual(["Quality compounders", "Dilution watch (red flags)", "Cash-rich small caps"]);

  await page.getByLabel("A Glint saved-screens file").setInputFiles(file);
  await expect(page.getByRole("list", { name: "Saved screens" }).getByRole("listitem")).toHaveCount(6);

  // A file that isn't an export is refused, and nothing is added.
  await page.getByLabel("A Glint saved-screens file").setInputFiles({ name: "notes.json", mimeType: "application/json", buffer: Buffer.from("not json") });
  await expect(page.getByText("That file isn't a Glint export")).toBeVisible();
  await expect(page.getByRole("list", { name: "Saved screens" }).getByRole("listitem")).toHaveCount(6);
});
