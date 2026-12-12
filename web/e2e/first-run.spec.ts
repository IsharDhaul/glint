import { expect, type Page, test } from "@playwright/test";

// A first run with no terminal (WT-52 step 7, the WT-50 hardening item): from Home, a preset,
// then a company, then "Start the paper fund", all in the browser. `?mock=fresh` is mock mode
// with no fund until the button is pressed; the fund it then shows is the engine's illustrative
// one, labelled as synthetic.

/** Opens a page in the first-run scenario once the page has kept it: a link followed before the
 * mock worker mounts is a full load without `?mock=fresh`, which falls back to the ok scenario. */
async function openFresh(page: Page, path: string) {
  await page.goto(`${path}?mock=fresh`);
  await page.waitForFunction(() => sessionStorage.getItem("glint.mockScenario") === "fresh");
}

test("Home → a preset → a company → Start the paper fund", async ({ page }) => {
  await openFresh(page, "/");
  await page.getByRole("link", { name: "Open the screener", exact: true }).click();
  await expect(page).toHaveURL(/\/screener/);

  await page.getByRole("button", { name: "Presets" }).click();
  await page.getByRole("menuitem", { name: /Quality compounders/ }).click();
  await expect(page.getByRole("heading", { name: "Quality compounders" })).toBeVisible();

  await page.locator("tbody tr[data-index]").first().click();
  // The drawer's link carries the screen once it has it; a link followed before then drops it.
  await expect(page.getByRole("link", { name: "Full page" })).toHaveAttribute("href", /\?s=/);
  await page.getByRole("link", { name: "Full page" }).click();
  await expect(page).toHaveURL(/\/screener\/SYN(?:\d{4}|[QW])\?s=/);
  await expect(page.locator("[data-verdict]")).toHaveText(/of Quality compounders's filters\.$/);

  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Fund" }).click();
  await expect(page).toHaveURL(/\/fund$/);
  await expect(page.getByText("No fund yet", { exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Fund value" })).toHaveCount(0);

  await page.getByRole("button", { name: "Start the paper fund" }).click();
  await expect(page.getByText("No fund yet", { exact: true })).toBeHidden();
  await expect(page.getByRole("main")).toContainText("Illustrative paper fund (synthetic data). Started");
  await expect(page.getByRole("region", { name: "Fund value" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Start the paper fund" })).toHaveCount(0);

  // Started stays started for the tab, as a real fund stays in user.sqlite.
  await page.reload();
  await expect(page.getByRole("region", { name: "Fund value" })).toBeVisible();
});

test("before the fund starts, Settings says there is no mandate and links to the fund", async ({ page }) => {
  await openFresh(page, "/settings");
  const mandate = page.getByRole("region", { name: "Mandate" });
  await expect(mandate).toContainText("There is no fund yet, so there is no mandate.");
  await mandate.getByRole("link", { name: "Start the paper fund" }).click();
  await expect(page).toHaveURL(/\/fund$/);
  await expect(page.getByRole("button", { name: "Start the paper fund" })).toBeVisible();
});

test("the button only starts a fund once: ok mode already has one", async ({ page }) => {
  await page.goto("/fund?mock=ok");
  await expect(page.getByRole("region", { name: "Fund value" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Start the paper fund" })).toHaveCount(0);
});

test("the same first run with the keyboard alone", async ({ page }) => {
  await openFresh(page, "/");
  const press = async (target: import("@playwright/test").Locator, key = "Enter") => {
    await target.focus();
    await page.keyboard.press(key);
  };
  await press(page.getByRole("link", { name: "Open the screener", exact: true }));
  await expect(page).toHaveURL(/\/screener/);

  await press(page.getByRole("button", { name: "Presets" }));
  await press(page.getByRole("menuitem", { name: /Quality compounders/ }));
  await expect(page.getByRole("heading", { name: "Quality compounders" })).toBeVisible();

  await expect(page.locator("tbody tr[data-index]").first()).toBeVisible();
  await page.locator("body").press("j"); // into the results
  await expect(page.locator("tbody tr[data-index]").first()).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("link", { name: "Full page" })).toHaveAttribute("href", /\?s=/);
  await press(page.getByRole("link", { name: "Full page" }));
  await expect(page).toHaveURL(/\/screener\/SYN(?:\d{4}|[QW])\?s=/);

  await press(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Fund" }));
  await expect(page).toHaveURL(/\/fund$/);
  const start = page.getByRole("button", { name: "Start the paper fund" });
  await press(start);
  await expect(page.getByRole("region", { name: "Fund value" })).toBeVisible();
});

test("switching scenario by URL starts the first run over", async ({ page }) => {
  await openFresh(page, "/fund");
  await page.getByRole("button", { name: "Start the paper fund" }).click();
  await expect(page.getByRole("region", { name: "Fund value" })).toBeVisible();
  await page.goto("/fund?mock=ok");
  await expect(page.getByRole("region", { name: "Fund value" })).toBeVisible();
  await openFresh(page, "/fund");
  await expect(page.getByText("No fund yet", { exact: true })).toBeVisible();
});
