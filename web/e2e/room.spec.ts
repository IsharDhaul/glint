import { expect, test } from "@playwright/test";

// The agent room (docs/design/HANDOFF.md §5, WT-48; WT-54): a recorded debate replayed by the
// engine, turns in three colours with a mandate check between them, and your decision. The mock
// holds two: the synthetic suite's debate (listed) and the first live debate on a real company,
// replayed on its frozen world (served by id).

const ID = "00000000000000000000000000000062";
const LIVE = "0000000000000000000000003b9aca05";

test("the room lists the debate waiting for you and opens it", async ({
  page,
}) => {
  await page.goto("/fund/room?mock=ok");
  await expect(
    page.getByRole("heading", { level: 1, name: "Agent room" }),
  ).toBeVisible();
  await expect(page.getByRole("main")).toContainText(
    "Every order needs your approval. Paper money only.",
  );
  const row = page.getByRole("list", { name: "Debates" }).getByRole("listitem");
  await expect(row).toHaveCount(1);
  await expect(row).toContainText("SYN0001");
  await expect(row).toContainText("Waiting for your decision");
  await row.getByRole("link").click();
  await expect(page).toHaveURL(new RegExp(`/fund/room/${ID}`));
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Buy SYN0001?",
  );
});

test("starting a debate shows the month's spend and says why mock mode can't", async ({
  page,
}) => {
  await page.goto("/fund/room?mock=ok");
  const start = page.getByRole("form", { name: "Start a debate" });
  await start.getByLabel("Ticker").fill("adbe");
  await expect(
    start.getByRole("button", { name: "Start the debate" }),
  ).toBeDisabled();
  const main = page.getByRole("main");
  await expect(main).toContainText("Model spend this month $0.11 of $50.00");
  await expect(main).toContainText("one run is capped at $1.00");
  await expect(main.getByRole("note")).toContainText(
    "Mock mode replays one recorded debate and can't run a new one.",
  );
});

test("turns and mandate checks are in order; every turn says its numbers were traced", async ({
  page,
}) => {
  await page.goto(`/fund/room/${ID}?mock=ok`);
  const steps = page
    .getByRole("list", { name: "The debate, in order" })
    .locator("> li");
  await expect(steps).toHaveCount(6);
  await expect(steps.nth(0).getByRole("heading")).toHaveText(
    "Proposes 5.0% of the fund",
  );
  await expect(steps.nth(1)).toContainText(
    "Mandate check on the proposal: every limit passes.",
  );
  await expect(steps.nth(1)).toContainText(
    "Largest size every limit allows: 15.0%.",
  );
  await expect(steps.nth(2).getByRole("heading")).toHaveText(
    "Accepts up to 3.0%",
  );
  await expect(steps.nth(3).getByRole("heading")).toHaveText(
    "Revises to 3.0% of the fund",
  );
  await expect(steps.nth(4)).toContainText(
    "Mandate check on the revised proposal",
  );
  await expect(steps.nth(5).getByRole("heading")).toHaveText(
    "Approves at 3.0%",
  );
  await expect(page.locator("[data-turn]")).toHaveCount(4);
  for (const turn of await page.locator("[data-turn]").all())
    await expect(turn).toContainText("Every number traced to its source");
  // The prose is a model's: labelled, with the roles named in words as well as colour.
  await expect(
    page.getByRole("main").locator('[data-provenance="illustrative"]'),
  ).toBeVisible();
  // "Real" says where the figures come from (a calculation on the build), as on Home and the
  // price panel; on a synthetic company it never stands without the banner that says so.
  await expect(
    page.getByRole("main").locator('[data-provenance="real"]'),
  ).toContainText("Real: figures from research report");
  await expect(
    page.getByText("Synthetic data: these are not real companies"),
  ).toBeVisible();
  await expect(steps.nth(2)).toContainText("Risk manager");
  // A check opens to the engine's own sentences.
  await steps
    .nth(1)
    .getByText(/The 8 limits/)
    .click();
  await expect(steps.nth(1)).toContainText(
    "SYN0001 would be 5.0% against a 15% limit.",
  );
});

test("you can approve at a smaller size, with a reason; the page says what happened", async ({
  page,
}) => {
  await page.goto(`/fund/room/${ID}?mock=ok`);
  const bar = page.getByRole("region", { name: "Your decision" });
  await expect(bar).toContainText(
    "Up to the checked size, 3.0%. The portfolio manager chose 3.0%.",
  );
  await expect(bar).toContainText(
    "It fills at the close of the first trading session after today, on paper.",
  );
  const slider = bar.getByRole("slider", {
    name: "Size, as a share of the fund",
  });
  await expect(slider).toHaveAttribute("aria-valuetext", "3.0%");
  await slider.focus();
  for (let i = 0; i < 4; i++) await page.keyboard.press("ArrowLeft");
  await expect(slider).toHaveAttribute("aria-valuetext", "2.0%");
  // It can't go past the checked size.
  for (let i = 0; i < 12; i++) await page.keyboard.press("ArrowRight");
  await expect(slider).toHaveAttribute("aria-valuetext", "3.0%");
  for (let i = 0; i < 4; i++) await page.keyboard.press("ArrowLeft");
  await bar
    .getByLabel("Your reason (kept in the ledger)")
    .fill("Smaller until the 10-K lands");
  await bar.getByRole("button", { name: "Approve at 2.0%" }).click();

  const decision = page.getByRole("region", { name: "The decision" });
  await expect(decision.getByRole("heading")).toHaveText(
    "Approved at a smaller size at 2.0%",
  );
  await expect(decision).toContainText("Decided by you");
  await expect(decision).toContainText(
    "It fills at the close of the first trading session after the decision, never at an earlier close",
  );
  await expect(decision).toContainText("Reason: Smaller until the 10-K lands");
  await expect(decision).toContainText("Sell if it falls 20.0% from cost");
  await expect(
    page.getByText(
      "SYN0001 at 2.0% of the fund. It fills at the close of the first trading session after today, on paper.",
    ),
  ).toBeVisible();
  // The bar is gone: a debate is decided once.
  await expect(bar).toHaveCount(0);
});

test("rejecting orders nothing; an unknown debate says so", async ({
  page,
}) => {
  await page.goto(`/fund/room/${ID}?mock=ok`);
  await page
    .getByRole("region", { name: "Your decision" })
    .getByRole("button", { name: "Reject" })
    .click();
  const decision = page.getByRole("region", { name: "The decision" });
  await expect(decision.getByRole("heading")).toHaveText("Rejected");
  await expect(decision).toContainText("Nothing was ordered.");

  await page.goto("/fund/room/nope?mock=ok");
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "There is no debate with the id nope.",
  );
});

test("the first live debate, replayed: a real company, every turn grounded, triggers in words", async ({
  page,
}) => {
  await page.goto(`/fund/room/${LIVE}?mock=ok`);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Buy ADBE?",
  );
  // A real company in mock mode (as the AAPL filing is): the page says where its figures are from.
  await expect(
    page.getByRole("main").locator('[data-provenance="real"]'),
  ).toContainText("Real: figures from research report a80fa8f5");
  const steps = page
    .getByRole("list", { name: "The debate, in order" })
    .locator("> li");
  await expect(steps).toHaveCount(6);
  await expect(steps.nth(0).getByRole("heading")).toHaveText(
    "Proposes 7.0% of the fund",
  );
  await expect(steps.nth(2).getByRole("heading")).toHaveText(
    "Accepts up to 5.0%",
  );
  await expect(steps.nth(3).getByRole("heading")).toHaveText(
    "Revises to 5.0% of the fund",
  );
  await expect(steps.nth(5).getByRole("heading")).toHaveText(
    "Approves at 5.0%",
  );
  const turns = page.locator("[data-turn]");
  await expect(turns).toHaveCount(4);
  for (const turn of await turns.all())
    await expect(turn).toContainText("Every number traced to its source");
  await expect(turns.first()).toContainText("Where it differs from the market");
  await expect(turns.first()).toContainText("Sell if it falls 20.0% from cost");
  // The live run wrote trigger code into its prose; the inputs now name triggers in words.
  await expect(page.getByRole("main")).not.toContainText(/stop_loss|lag_spy|take_profit/);
  await steps
    .nth(1)
    .getByText(/The 8 limits/)
    .click();
  await expect(steps.nth(1)).toContainText(
    "ADBE would be 7.0% against a 15% limit.",
  );
});

test("phones: the debate fits and the decision bar is one row until you open it", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/fund/room/${ID}?mock=ok`);
  const bar = page.getByRole("region", { name: "Your decision" });
  await expect(bar).toBeVisible();
  const slider = bar.getByRole("slider", {
    name: "Size, as a share of the fund",
  });
  await expect(slider).toBeHidden();
  expect((await bar.boundingBox())?.height ?? 999).toBeLessThan(844 / 4);
  const more = bar.getByRole("button", { name: "Size and reason" });
  await expect(more).toHaveAttribute("aria-expanded", "false");
  await more.click();
  await expect(slider).toBeVisible();
  await expect(bar.getByLabel("Your reason (kept in the ledger)")).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
