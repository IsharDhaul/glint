import { expect, test } from "@playwright/test";

// The agent room (docs/design/HANDOFF.md §5, WT-48): a recorded debate replayed by the engine,
// turns in three colours with a mandate check between them, and your decision.

const ID = "00000000000000000000000000000062";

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

test("turns and mandate checks are in order; every turn says its numbers were traced", async ({
  page,
}) => {
  await page.goto(`/fund/room/${ID}?mock=ok`);
  const steps = page
    .getByRole("list", { name: "The debate, in order" })
    .locator("> li");
  await expect(steps).toHaveCount(6);
  await expect(steps.nth(0).getByRole("heading")).toHaveText(
    "Proposes 6.0% of the fund",
  );
  await expect(steps.nth(1)).toContainText(
    "Mandate check on the proposal: every limit passes.",
  );
  await expect(steps.nth(1)).toContainText(
    "Largest size every limit allows: 15.0%.",
  );
  await expect(steps.nth(2).getByRole("heading")).toHaveText(
    "Accepts up to 4.0%",
  );
  await expect(steps.nth(3).getByRole("heading")).toHaveText(
    "Revises to 4.0% of the fund",
  );
  await expect(steps.nth(4)).toContainText(
    "Mandate check on the revised proposal",
  );
  await expect(steps.nth(5).getByRole("heading")).toHaveText(
    "Approves at 4.0%",
  );
  await expect(page.locator("[data-turn]")).toHaveCount(4);
  for (const turn of await page.locator("[data-turn]").all())
    await expect(turn).toContainText("Every number traced to its source");
  // The prose is a model's: labelled, with the roles named in words as well as colour.
  await expect(
    page.getByRole("main").locator('[data-provenance="illustrative"]'),
  ).toBeVisible();
  await expect(steps.nth(2)).toContainText("Risk manager");
  // A check opens to the engine's own sentences.
  await steps
    .nth(1)
    .getByText(/The 8 limits/)
    .click();
  await expect(steps.nth(1)).toContainText(
    "SYN0001 would be 6.0% against a 15% limit.",
  );
});

test("you can approve at a smaller size, with a reason; the page says what happened", async ({
  page,
}) => {
  await page.goto(`/fund/room/${ID}?mock=ok`);
  const bar = page.getByRole("region", { name: "Your decision" });
  await expect(bar).toContainText(
    "Up to the checked size, 4.0%. The portfolio manager chose 4.0%.",
  );
  const slider = bar.getByRole("slider", {
    name: "Size, as a share of the fund",
  });
  await expect(slider).toHaveAttribute("aria-valuetext", "4.0%");
  await slider.focus();
  for (let i = 0; i < 4; i++) await page.keyboard.press("ArrowLeft");
  await expect(slider).toHaveAttribute("aria-valuetext", "3.0%");
  // It can't go past the checked size.
  for (let i = 0; i < 12; i++) await page.keyboard.press("ArrowRight");
  await expect(slider).toHaveAttribute("aria-valuetext", "4.0%");
  for (let i = 0; i < 4; i++) await page.keyboard.press("ArrowLeft");
  await bar
    .getByLabel("Your reason (kept in the ledger)")
    .fill("Smaller until the 10-K lands");
  await bar.getByRole("button", { name: "Approve at 3.0%" }).click();

  const decision = page.getByRole("region", { name: "The decision" });
  await expect(decision.getByRole("heading")).toHaveText(
    "Approved at a smaller size at 3.0%",
  );
  await expect(decision).toContainText("Decided by you");
  await expect(decision).toContainText(
    "The order is on paper and fills at the next close.",
  );
  await expect(decision).toContainText("Reason: Smaller until the 10-K lands");
  await expect(decision).toContainText("Sell if it falls 20.0% from cost");
  await expect(
    page.getByText(
      "SYN0001 at 3.0% of the fund, on paper. It fills at the next close.",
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

test("phones: the debate and the decision bar fit", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/fund/room/${ID}?mock=ok`);
  await expect(
    page.getByRole("region", { name: "Your decision" }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
