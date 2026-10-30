import { expect, test, type Page } from "@playwright/test";

const rows = (page: Page) => page.locator("tbody tr[data-index]");

async function openPreset(page: Page) {
  await page.getByRole("button", { name: "Presets" }).click();
  await page.getByRole("menuitem", { name: /Quality compounders/ }).click();
  await expect(page.getByRole("list", { name: /Sieve/ })).toContainText("ROIC ≥ 15.0%");
}

test.describe("states (SPEC §3.3)", () => {
  test("loading: skeleton first, then results", async ({ page }) => {
    await page.goto("/?mock=slow");
    await expect(page.getByRole("status", { name: "Loading results" })).toBeVisible();
    await expect(rows(page).first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole("status", { name: "Loading results" })).toHaveCount(0);
  });

  test("API down mid-session: banner, last results kept and greyed out", async ({ page }) => {
    // No ?mock= in the URL: the scenario then comes from sessionStorage, which the test flips.
    await page.goto("/");
    await page.evaluate(() => sessionStorage.setItem("glint.mockScenario", "ok"));
    await openPreset(page);
    const first = (await rows(page).first().getByRole("rowheader").textContent()) ?? "";
    await page.evaluate(() => sessionStorage.setItem("glint.mockScenario", "down"));
    await page.getByRole("button", { name: "Remove filter: FCF margin" }).click();
    await expect(page.getByRole("alert").filter({ hasText: "API unreachable" })).toContainText("Showing the last results");
    await expect(rows(page).first()).toContainText(first);
    await expect(page.locator("div.opacity-50").filter({ has: page.getByRole("table") })).toBeVisible();
    await page.evaluate(() => sessionStorage.setItem("glint.mockScenario", "ok"));
  });

  test("API down from the start: banner without promising old results", async ({ page }) => {
    await page.goto("/?mock=down");
    const banner = page.getByRole("alert").filter({ hasText: "API unreachable" });
    await expect(banner).toBeVisible();
    await expect(banner).not.toContainText("last results");
    await page.goto("/?mock=ok");
  });

  test("empty result: sieve, binding filter to loosen, near misses", async ({ page }) => {
    await page.goto("/?mock=empty");
    await openPreset(page);
    await expect(page.getByText("No companies pass.")).toBeVisible();
    await expect(page.getByText(/Loosen the binding filter:/)).toBeVisible();
    await expect(page.getByRole("region", { name: "Near misses" })).toBeVisible();
    await page.goto("/?mock=ok");
  });

  test("no build yet: the command to run", async ({ page }) => {
    await page.goto("/?mock=nobuild");
    await expect(page.getByRole("alert").filter({ hasText: "No build yet." })).toContainText("glint refresh");
    await expect(page.getByRole("status").filter({ hasText: "No build yet" }).first()).toBeVisible(); // as-of line
    await page.goto("/?mock=ok");
  });
});

test.describe("keyboard and accessibility (SPEC §3.3, §3.5)", () => {
  test("? lists the shortcuts; Esc closes and focus returns", async ({ page }) => {
    await page.goto("/?mock=ok");
    await expect(rows(page).first()).toBeVisible();
    await page.keyboard.press("?");
    const dialog = page.getByRole("dialog", { name: "Keyboard shortcuts" });
    await expect(dialog).toContainText("Add a filter");
    await expect(dialog.getByRole("button", { name: /Close/ })).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
  });

  test("j from anywhere jumps into the results; shortcuts stay off while typing", async ({ page }) => {
    await page.goto("/?mock=ok");
    await expect(rows(page).first()).toBeVisible();
    await page.locator("body").press("j");
    await expect(rows(page).first()).toBeFocused();
    await page.keyboard.press("j");
    await expect(rows(page).nth(1)).toBeFocused();

    await page.getByRole("button", { name: "+ Filter" }).click();
    await page.getByRole("combobox", { name: "Search metrics" }).fill("roic");
    await page.keyboard.press("Enter");
    const input = page.getByRole("textbox", { name: "ROIC threshold" });
    await input.fill("1");
    await input.press("f");
    await input.press("j");
    await expect(page.getByRole("dialog", { name: "Add a filter" })).toBeHidden();
    await expect(input).toBeFocused();
  });

  test("focus rings are the accent colour", async ({ page }) => {
    await page.goto("/?mock=ok");
    await expect(rows(page).first()).toBeVisible();
    const button = page.getByRole("button", { name: "+ Filter" });
    await button.focus();
    await page.keyboard.press("Shift+Tab");
    await page.keyboard.press("Tab");
    const ring = () =>
      button.evaluate((el) => {
        const s = getComputedStyle(el);
        const hex = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim();
        const accent = `rgb(${[1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)).join(", ")})`;
        return `${s.outlineStyle} ${s.outlineWidth} ${s.outlineColor === accent ? "accent" : s.outlineColor}`;
      });
    // transition-colors also fades outline-color in, so wait for it to settle.
    await expect.poll(ring).toBe("solid 2px accent");
  });

  test("reduced motion turns off animation and transitions", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/?mock=ok");
    await expect(rows(page).first()).toBeVisible();
    await rows(page).first().click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    const motion = await dialog.evaluate((el) => {
      const pulse = document.createElement("div");
      pulse.className = "animate-pulse glint-new";
      document.body.append(pulse);
      const p = getComputedStyle(pulse);
      const out = { transition: getComputedStyle(el).transitionDuration, animation: p.animationName };
      pulse.remove();
      return out;
    });
    expect(motion.transition).toBe("0s");
    expect(motion.animation).toBe("none");
  });

  test("the synthetic banner can't be hidden and is on every page", async ({ page }) => {
    for (const path of ["/", "/presets", "/metrics", "/about", "/company/SYN0001"]) {
      await page.goto(`${path}?mock=ok`);
      const banner = page.getByTestId("synthetic-banner");
      await expect(banner, path).toHaveText("SYNTHETIC DATA: NOT REAL COMPANIES");
      await expect(banner.getByRole("button")).toHaveCount(0);
    }
  });
});
