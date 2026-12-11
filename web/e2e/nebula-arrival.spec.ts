import { expect, type Page, test } from "@playwright/test";

// The arrival at Nebula (WT-73, docs/design/MOTION.md §9a): typing in Home's bar carries you to
// /nebula with your words in the composer. Typing is never blocked and no keystroke is lost; the
// trip sends nothing.

/** Forty characters, typed with no delay between keys. */
const FORTY = "What protects Adobe's margin over time??";

const composer = (page: Page) => page.locator("#nebula-composer");
const homeBar = (page: Page) => page.locator("#ask");

/** Requests that could start a model or write anything: any /api call that isn't a GET, bar the screener's read. */
function watchWrites(page: Page) {
  const writes: string[] = [];
  page.on("request", (r) => {
    const url = new URL(r.url());
    if (!url.pathname.startsWith("/api/") || r.method() === "GET") return;
    if (`${r.method()} ${url.pathname}` !== "POST /api/screen") writes.push(`${r.method()} ${url.pathname}`);
  });
  return writes;
}

async function openHome(page: Page) {
  await page.goto("/?mock=ok");
  await page.waitForLoadState("networkidle");
}

/** The composer holds `text`, has focus, and the caret sits at its end. */
async function landedWith(page: Page, text: string) {
  await expect(page).toHaveURL(/\/nebula$/, { timeout: 20_000 });
  await expect(composer(page)).toHaveValue(text);
  await expect(composer(page)).toBeFocused();
  const caret = await composer(page).evaluate((el: HTMLTextAreaElement) => [el.selectionStart, el.selectionEnd]);
  expect(caret).toEqual([text.length, text.length]);
}

test.describe("the arrival", () => {
  test("forty characters typed with no delay on Home all arrive in the composer, focused, caret at the end; nothing is sent", async ({ page }) => {
    const writes = watchWrites(page);
    await openHome(page);
    await homeBar(page).focus();
    await page.keyboard.type(FORTY);
    await landedWith(page, FORTY);
    await page.waitForLoadState("networkidle");
    expect(writes).toEqual([]);
  });

  test("a paste travels, whole", async ({ page }) => {
    await openHome(page);
    await homeBar(page).focus();
    await page.keyboard.insertText("Pitch Adobe long, ten slides");
    await landedWith(page, "Pitch Adobe long, ten slides");
  });

  test("an input method composes on Home, and the composed text arrives whole", async ({ page }) => {
    await openHome(page);
    await homeBar(page).focus();
    const cdp = await page.context().newCDPSession(page);
    await cdp.send("Input.imeSetComposition", { text: "に", selectionStart: 1, selectionEnd: 1 });
    await cdp.send("Input.imeSetComposition", { text: "にほん", selectionStart: 3, selectionEnd: 3 });
    // Still composing: still on Home.
    await page.waitForTimeout(400);
    await expect(page).toHaveURL(/\/\?mock=ok$/);
    await cdp.send("Input.insertText", { text: "日本" });
    await landedWith(page, "日本");
  });

  test("a shortcut and a deletion stay on Home", async ({ page }) => {
    await openHome(page);
    await homeBar(page).focus();
    await page.keyboard.press("ControlOrMeta+a");
    await page.keyboard.press("Backspace");
    await page.keyboard.press("Shift+Enter");
    await page.waitForTimeout(500);
    await expect(page).toHaveURL(/\/\?mock=ok$/);
  });

  test("the closing bar at the foot of Home travels too", async ({ page }) => {
    await openHome(page);
    await page.locator("#ask-close").focus();
    await page.keyboard.type("Find quality compounders");
    await landedWith(page, "Find quality compounders");
  });

  test.describe("reduced motion", () => {
    test.use({ reducedMotion: "reduce" });
    test("forty characters typed with no delay arrive the same", async ({ page }) => {
      await openHome(page);
      await homeBar(page).focus();
      await page.keyboard.type(FORTY);
      await landedWith(page, FORTY);
    });
  });
});
