import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

// "Generate report" (WT-53 step 2): the cost is on the page before anything starts, a model is
// called only after a second, explicit press, and opening a page never calls one. The job's
// lifecycle is scripted at `window.fetch` (above the mock service worker), because mock mode
// never calls a model.

const JOB = { id: "job1", kind: "research", ref_kind: null, ref_id: null, error: null, created_at: "2026-12-07T10:00:00Z", started_at: null, finished_at: null };

/** Script the research POST, the job's polls and the meter. `spend` is what /api/usage says after the job. */
async function scriptModel(page: Page, opts: { ticker?: string; modelAvailable?: boolean; spentBefore?: number; spentAfter?: number; fail?: string; reportAfterDone?: "plain" | "full" } = {}) {
  await page.addInitScript(
    ({ job, o }) => {
      const w = window as unknown as { __gen: { posts: unknown[]; polls: number; seq: string[] } };
      w.__gen = { posts: [], polls: 0, seq: [] };
      const orig = window.fetch.bind(window);
      const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
      window.fetch = async (input, init) => {
        const req = input instanceof Request ? input : new Request(input, init);
        const url = new URL(req.url);
        if (req.method === "POST" && url.pathname === `/api/research/${o.ticker ?? "SYN0001"}`) {
          w.__gen.seq.push("post");
          w.__gen.posts.push(JSON.parse(await req.clone().text()));
          return json(202, { build_id: "synthetic", job: { ...job, status: "queued" } });
        }
        if (req.method === "GET" && url.pathname === "/api/jobs/job1") {
          w.__gen.polls += 1;
          const status = w.__gen.polls < 2 ? "running" : o.fail ? "failed" : "done";
          return json(200, { build_id: "synthetic", job: { ...job, status, error: status === "failed" ? o.fail : null } });
        }
        // Once the job is done the report exists (or, for a plain one, has become a written one).
        if (req.method === "GET" && url.pathname === `/api/research/${o.ticker ?? "SYN0001"}` && w.__gen.polls >= 2 && o.reportAfterDone) {
          const res = await orig(new Request(new URL("/api/research/SYN0001", req.url)));
          const body = await res.json();
          if (o.reportAfterDone === "full") body.report = { ...body.report, mode: "full", plain_reason: null };
          return json(200, body);
        }
        if (req.method === "GET" && url.pathname === "/api/usage") {
          w.__gen.seq.push("usage");
          const res = await orig(req);
          const body = await res.json();
          const done = w.__gen.polls >= 2;
          return json(200, {
            ...body,
            model_available: o.modelAvailable ?? true,
            spent_usd: done && o.spentAfter !== undefined ? o.spentAfter : (o.spentBefore ?? body.spent_usd),
            by_purpose: [{ purpose: "research_section", calls: 8, cost_usd: 0.08 }],
          });
        }
        return orig(req);
      };
    },
    { job: JOB, o: opts },
  );
}

const posts = (page: Page) => page.evaluate(() => (window as unknown as { __gen: { posts: unknown[] } }).__gen?.posts ?? []);

test("opening a report or an empty report page never calls a model", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (r) => {
    if (new URL(r.url()).pathname.startsWith("/api/research") && r.method() !== "GET") asked.push(`${r.method()} ${new URL(r.url()).pathname}`);
  });
  for (const t of ["SYN0001", "SYN0100"]) {
    await page.goto(`/research/${t}?mock=ok`);
    await expect(page.getByRole("heading", { level: 2, name: "Write the narrative" })).toBeVisible();
    await page.waitForLoadState("networkidle");
  }
  expect(asked).toEqual([]);
});

test("the cost is shown first; one press asks, a second starts, and nothing starts before it", async ({ page }) => {
  await scriptModel(page, { spentBefore: 1, spentAfter: 1.07 });
  await page.goto("/research/SYN0001?mock=ok");
  const card = page.getByRole("region", { name: "Write the narrative" });
  await expect(card.getByTestId("spent")).toContainText("$1.00 of $50.00");
  await expect(card).toContainText("This run stops at");
  await expect(card.getByTestId("estimate")).toContainText("about $0.08");
  await expect(card.getByTestId("estimate")).toContainText("the average of 8 earlier section calls this month");
  await expect(card.getByTestId("estimate")).toContainText("cheaper cached calls included");
  await expect(card.getByTestId("estimate")).toContainText("× 8 sections");
  expect(await posts(page)).toEqual([]);

  await card.getByRole("button", { name: "Generate report" }).click();
  const confirm = card.getByRole("group", { name: "Confirm the run" });
  await expect(confirm).toContainText("This asks Nebula, which calls a model charged to your key");
  await expect(confirm.getByRole("button", { name: "Start the run" })).toBeFocused();
  expect(await posts(page)).toEqual([]); // still nothing asked

  await confirm.getByRole("button", { name: "Cancel" }).click();
  await expect(card.getByRole("button", { name: "Generate report" })).toBeFocused();
  expect(await posts(page)).toEqual([]);

  await card.getByRole("button", { name: "Generate report" }).click();
  await card.getByRole("button", { name: "Start the run" }).click();
  await expect(card.getByRole("status")).toContainText(/Queued|Writing/);
  await expect(card.getByTestId("done")).toContainText("The report was written; it cost $0.07.");
  expect(await posts(page)).toEqual([{ no_llm: false }]);
});

test("a failed run says why and can be tried again", async ({ page }) => {
  await scriptModel(page, { fail: "The run budget of $1.00 was reached." });
  await page.goto("/research/SYN0001?mock=ok");
  const card = page.getByRole("region", { name: "Write the narrative" });
  await card.getByRole("button", { name: "Generate report" }).click();
  await card.getByRole("button", { name: "Start the run" }).click();
  await expect(card.getByRole("alert")).toContainText("The run budget of $1.00 was reached.");
  await expect(card.getByRole("button", { name: "Generate report" })).toBeEnabled();
});

test("with no model key it says why, cannot start, and offers the plain report when there is none", async ({ page }) => {
  await scriptModel(page, { modelAvailable: false });
  await page.goto("/research/SYN0100?mock=ok");
  const card = page.getByRole("region", { name: "Write the narrative" });
  await expect(card.getByTestId("blocked")).toContainText("No model key is set");
  await expect(card.getByRole("button", { name: "Generate report" })).toBeDisabled();
  await expect(card.getByRole("button", { name: "Make the plain report instead" })).toBeEnabled();
  expect(await posts(page)).toEqual([]);
});

test("a spent budget says so", async ({ page }) => {
  await scriptModel(page, { spentBefore: 50 });
  await page.goto("/research/SYN0001?mock=ok");
  const card = page.getByRole("region", { name: "Write the narrative" });
  await expect(card.getByTestId("blocked")).toContainText("budget of $50.00 is spent");
  await expect(card.getByRole("button", { name: "Generate report" })).toBeDisabled();
});

test("in mock mode, starting a run says mock mode never calls a model", async ({ page }) => {
  await page.goto("/research/SYN0001?mock=ok");
  const card = page.getByRole("region", { name: "Write the narrative" });
  await card.getByRole("button", { name: "Generate report" }).click();
  await card.getByRole("button", { name: "Start the run" }).click();
  await expect(card.getByRole("alert")).toContainText("Mock mode never calls a model");
});

test("the 'it cost' message survives the report arriving: from no report, and from plain to written", async ({ page }) => {
  // From no report: the card moves from the empty state into the report.
  await scriptModel(page, { ticker: "SYN0100", spentBefore: 1, spentAfter: 1.07, reportAfterDone: "plain" });
  await page.goto("/research/SYN0100?mock=ok");
  const card = page.getByRole("region", { name: "Write the narrative" });
  await card.getByRole("button", { name: "Generate report" }).click();
  await card.getByRole("button", { name: "Start the run" }).click();
  await expect(page.getByRole("note").filter({ hasText: "Plain view." })).toBeVisible(); // the report arrived
  await expect(page.getByRole("region", { name: "Write the narrative" }).getByTestId("done")).toContainText("The report was written; it cost $0.07.");
});

test("a plain report that becomes a written one keeps the card, its message and its cost", async ({ page }) => {
  await scriptModel(page, { spentBefore: 1, spentAfter: 1.07, reportAfterDone: "full" });
  await page.goto("/research/SYN0001?mock=ok");
  const card = page.getByRole("region", { name: "Write the narrative" });
  await card.getByRole("button", { name: "Generate report" }).click();
  await card.getByRole("button", { name: "Start the run" }).click();
  await expect(page.getByRole("note").filter({ hasText: "Plain view." })).toHaveCount(0); // it is a written report now
  await expect(page.getByRole("region", { name: "Write the narrative" }).getByTestId("done")).toContainText("The report was written; it cost $0.07.");
});

test("the meter is read again at the press, before the run, so the cost reported is this run's alone", async ({ page }) => {
  await scriptModel(page, { spentBefore: 1, spentAfter: 1.07 });
  const seq = () => page.evaluate(() => (window as unknown as { __gen: { seq: string[] } }).__gen.seq);
  await page.goto("/research/SYN0001?mock=ok");
  const card = page.getByRole("region", { name: "Write the narrative" });
  await card.getByRole("button", { name: "Generate report" }).click();
  await expect(card.getByRole("group", { name: "Confirm the run" })).toBeVisible();
  const mark = (await seq()).length;
  await card.getByRole("button", { name: "Start the run" }).click();
  await expect(card.getByTestId("done")).toBeVisible();
  const after = (await seq()).slice(mark);
  expect(after.indexOf("usage")).toBeGreaterThanOrEqual(0);
  expect(after.indexOf("post")).toBeGreaterThan(after.indexOf("usage")); // read first, then asked
});

test("a budget that can't cover the estimate warns but does not stop the run", async ({ page }) => {
  await scriptModel(page, { spentBefore: 49.95 });
  await page.goto("/research/SYN0001?mock=ok");
  const card = page.getByRole("region", { name: "Write the narrative" });
  await expect(card.getByTestId("caution")).toContainText("of this month's budget is left");
  await expect(card.getByRole("button", { name: "Generate report" })).toBeEnabled();
});

for (const width of [1440, 390]) {
  test(`axe is clean on the Generate card, idle and asking to confirm, at ${String(width)} wide`, async ({ page }) => {
    await scriptModel(page, {});
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/research/SYN0001?mock=ok");
    const card = page.getByRole("region", { name: "Write the narrative" });
    await expect(card.getByTestId("estimate")).toBeVisible();
    const scan = async () => {
      const res = await new AxeBuilder({ page }).include('[aria-labelledby="generate-h"]').withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      return res.violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => `${v.id}: ${v.help}`);
    };
    expect(await scan()).toEqual([]);
    await card.getByRole("button", { name: "Generate report" }).click();
    await expect(card.getByRole("group", { name: "Confirm the run" })).toBeVisible();
    expect(await scan()).toEqual([]);
  });
}

test("with no model key the blocked card is axe clean", async ({ page }) => {
  await scriptModel(page, { modelAvailable: false });
  await page.goto("/research/SYN0100?mock=ok");
  await expect(page.getByTestId("blocked")).toBeVisible();
  const res = await new AxeBuilder({ page }).include('[aria-labelledby="generate-h"]').withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(res.violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => v.id)).toEqual([]);
});
