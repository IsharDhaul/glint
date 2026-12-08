import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

// "Add to watchlist" from a company's pages (WT-53 step 4, HANDOFF.md §5): the W key opens a
// chooser, a list is picked or made, and the Saved page shows the company. Mock mode keeps the
// user's lists in memory for the page's lifetime, so the Saved page is reached by in-app links.

for (const [name, path] of [
  ["detail page", "/screener/SYN0010?mock=ok"],
  ["research report", "/research/SYN0010?mock=ok"],
] as const) {
  test(`W on the ${name} adds the company to a chosen list, and Saved shows it`, async ({ page }) => {
    const writes: string[] = [];
    page.on("request", (r) => {
      const u = new URL(r.url());
      if (u.pathname.startsWith("/api/watchlists") && r.method() !== "GET") writes.push(`${r.method()} ${u.pathname}`);
    });
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toContainText("SYN0010");
    await page.waitForLoadState("networkidle");
    expect(writes).toEqual([]); // loading writes nothing

    await page.getByRole("heading", { level: 1 }).click(); // focus off any field
    await page.keyboard.press("w");
    const dialog = page.getByRole("dialog", { name: "Add SYN0010 to a watchlist" });
    await expect(dialog).toBeVisible();
    await expect(dialog).not.toContainText("SYN0010 is already on it");
    const lists = dialog.getByRole("list", { name: "Your watchlists" });
    await expect(lists.getByRole("listitem").first()).toBeVisible();
    const first = lists.getByRole("listitem").first();
    const listName = (await first.locator("span").first().textContent()) ?? "";
    await first.getByRole("button").click();

    await expect(dialog).toBeHidden();
    await expect(page.getByText(`Added SYN0010 to ${listName}`)).toBeVisible();
    expect(writes).toEqual(["POST /api/watchlists/" + writes[0]!.split("/")[3] + "/items"]);

    // The toast's action goes to Saved (in the page, so the in-memory lists survive); the list
    // now holds the company, which the sample lists did not.
    await page.getByRole("button", { name: "Open Saved" }).click();
    await expect(page).toHaveURL(/\/saved$/);
    await page.getByRole("list", { name: "Watchlists" }).getByRole("button", { name: new RegExp(listName) }).click();
    await expect(page.getByRole("main")).toContainText("SYN0010");
  });
}

test("the dialog can make a new list and add to it", async ({ page }) => {
  await page.goto("/screener/SYN0010?mock=ok");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("SYN0010");
  await page.getByRole("button", { name: "Add to watchlist" }).click();
  const dialog = page.getByRole("dialog", { name: "Add SYN0010 to a watchlist" });
  await expect(dialog).toBeVisible();
  const field = dialog.getByLabel("Or start a new watchlist");
  await field.fill("Quiet compounders");
  await field.press("w"); // typing a w in the field is typing: the dialog stays and the letter lands
  await expect(field).toHaveValue("Quiet compoundersw");
  await field.fill("Quiet compounders");
  await dialog.getByRole("button", { name: "Make it and add" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText("Added SYN0010 to Quiet compounders")).toBeVisible();
  await page.getByRole("button", { name: "Open Saved" }).click();
  await expect(page.getByRole("main")).toContainText("Quiet compounders");
});

test("a list the company is already on says so; adding again changes nothing", async ({ page }) => {
  await page.goto("/screener/SYN0010?mock=ok");
  await page.getByRole("button", { name: "Add to watchlist" }).click();
  const dialog = page.getByRole("dialog", { name: "Add SYN0010 to a watchlist" });
  await dialog.getByRole("list", { name: "Your watchlists" }).getByRole("button").first().click();
  await expect(dialog).toBeHidden();
  await page.getByRole("button", { name: "Add to watchlist" }).click();
  await expect(dialog.getByRole("list", { name: "Your watchlists" }).getByRole("listitem").first()).toContainText("SYN0010 is already on it");
  // Choosing it again says so, instead of announcing an add that didn't happen.
  await dialog.getByRole("list", { name: "Your watchlists" }).getByRole("button").first().click();
  await expect(page.getByText(/SYN0010 was already on /)).toBeVisible();
});

test("if the add fails after making a list, trying again adds to that list, not to a second one", async ({ page }) => {
  await page.addInitScript(() => {
    const w = window as unknown as { __creates: number; __adds: number };
    w.__creates = 0;
    w.__adds = 0;
    const orig = window.fetch.bind(window);
    window.fetch = async (input, init) => {
      const req = input instanceof Request ? input : new Request(input, init);
      const u = new URL(req.url);
      if (req.method === "POST" && u.pathname === "/api/watchlists") w.__creates += 1;
      if (req.method === "POST" && /^\/api\/watchlists\/[^/]+\/items$/.test(u.pathname)) {
        w.__adds += 1;
        if (w.__adds === 1) return new Response(JSON.stringify({ build_id: "synthetic", error: "INTERNAL", message: "The user database is busy." }), { status: 500, headers: { "content-type": "application/json" } });
      }
      return orig(req);
    };
  });
  await page.goto("/screener/SYN0010?mock=ok");
  await page.getByRole("button", { name: "Add to watchlist" }).click();
  const dialog = page.getByRole("dialog", { name: "Add SYN0010 to a watchlist" });
  await dialog.getByLabel("Or start a new watchlist").fill("Retry list");
  await dialog.getByRole("button", { name: "Make it and add" }).click();
  await expect(dialog.getByRole("alert")).toContainText("The user database is busy.");
  await dialog.getByRole("button", { name: "Make it and add" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText("Added SYN0010 to Retry list")).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { __creates: number }).__creates)).toBe(1);
});

for (const width of [1440, 390]) {
  test(`axe is clean on the open watchlist dialog at ${String(width)} wide`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/screener/SYN0010?mock=ok");
    await page.getByRole("button", { name: "Add to watchlist" }).click();
    const dialog = page.getByRole("dialog", { name: "Add SYN0010 to a watchlist" });
    await expect(dialog.getByRole("list", { name: "Your watchlists" })).toBeVisible();
    const res = await new AxeBuilder({ page }).include('[role="dialog"]').withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(res.violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
}
