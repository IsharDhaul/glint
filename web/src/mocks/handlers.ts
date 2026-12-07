import { delay, http, HttpResponse, type HttpHandler } from "msw";
import type { components } from "@/lib/api/types";
import { decodeScreen } from "@/lib/screen/codec";
import type { Screen } from "@/lib/screen/types";
import { MOCK_DATA } from "./data";
import { AssumptionError, mockDcf } from "./dcf";
import { mockCompany, mockCsv, mockDistribution, mockHistoryPoints, mockScreen, mockSearch, mockSectors } from "./generate";
import { mockPresets } from "./presets";
import { noFundYet, readScenario, startFreshFund } from "./scenario";
import { mockSnapshot } from "./store";
import { type SavedSample, mockUserStore, type MockResult } from "./user";

type S = components["schemas"];

const data = MOCK_DATA;
const buildId = data.meta.build_id;

function error(status: number, code: S["ErrorCode"], message: string) {
  return HttpResponse.json<S["ErrorResponse"]>({ build_id: buildId, error: code, message }, { status });
}

/** The engine's answer to a fund route before the fund is started (?mock=fresh only). */
const noFund = () => (noFundYet() ? error(404, "NOT_FOUND", "No fund yet: start one with POST /api/fund/init") : undefined);

/** Applies the ?mock= scenario before every handler. Returns a response to short-circuit with. */
async function gate() {
  const scenario = readScenario();
  if (scenario === "slow") await delay(1500);
  else await delay(120); // a little latency so loading states are real
  if (scenario === "down") return HttpResponse.error();
  if (scenario === "nobuild") return error(503, "NO_BUILD", "No build yet. Run `glint refresh` first.");
  return null;
}

/** Mock mode's user data (WT-12 routes), in memory for the page's lifetime. Runs use the mock's
 * own screen engine, so a saved screen's total equals the same screen run on /screen. */
const userStore = mockUserStore(data);
let seeding: Promise<void> | null = null;
/** Seed the store with the engine's sample (web/mocks/saved.json) before the first user route. */
const seeded = () => (seeding ??= import("../../mocks/saved.json").then((m) => userStore.seed(m.default as unknown as SavedSample)));

function reply<T>(res: MockResult<T>) {
  if ("error" in res) {
    return HttpResponse.json<S["ErrorResponse"]>({ build_id: buildId, error: res.error, message: res.message, path: res.path ?? null }, { status: res.status });
  }
  return res.status === 204 ? new HttpResponse(null, { status: 204 }) : HttpResponse.json(res.body as object, { status: res.status });
}

type UserRoute = (req: { params: Record<string, string>; url: URL; body: unknown }) => MockResult<unknown>;

/** A user route: the ?mock= scenario gate, then the store. A body that isn't JSON reads as null. */
function user(method: "get" | "post" | "put" | "patch" | "delete", path: string, handle: UserRoute): HttpHandler {
  return http[method](`*${path}`, async ({ params, request }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    await seeded();
    let body: unknown = null;
    if (method === "post" || method === "put" || method === "patch") {
      try {
        body = await request.json();
      } catch {
        body = null;
      }
    }
    return reply(handle({ params: params as Record<string, string>, url: new URL(request.url), body }));
  });
}

const confirmOf = (url: URL) => url.searchParams.get("confirm");

// Fixed paths (export, import) come before /:id so they aren't read as an id.
type PitchMock = { list: S["PitchListResponse"]; pitches: Record<string, S["PitchResponse"]> };
type RoomMock = { debates: S["DebateListResponse"]; debate: Record<string, S["DebateResponse"]> };
/** A mandate version set in this tab (mock mode only). Cleared on reload. */
let mandate: S["Mandate"] | null = null;
/** Decisions taken in this tab (mock mode only). Cleared on reload. */
const decided = new Map<string, S["DebateResponse"]>();

const userHandlers: HttpHandler[] = [
  user("get", "/api/me", () => userStore.me()),
  user("get", "/api/me/settings", () => userStore.getSettings()),
  user("put", "/api/me/settings", ({ body }) => userStore.putSettings((body ?? {}) as Partial<S["MeSettings"]>)),
  user("get", "/api/me/layout", ({ url }) => userStore.getLayout(url.searchParams.get("page") || "dashboard")),
  user("put", "/api/me/layout", ({ body }) => userStore.putLayout((body ?? {}) as S["Layout"])),

  user("get", "/api/screens", () => userStore.listScreens()),
  user("post", "/api/screens", ({ body }) => userStore.createScreen(body as S["SavedScreenIn"])),
  user("get", "/api/screens/export", () => userStore.exportScreens()),
  user("post", "/api/screens/import", ({ body }) => userStore.importScreens(body as S["SavedScreensExport"])),
  user("get", "/api/screens/:id", ({ params }) => userStore.getScreen(params.id!)),
  user("put", "/api/screens/:id", ({ params, body }) => userStore.replaceScreen(params.id!, body as S["SavedScreenIn"])),
  user("patch", "/api/screens/:id", ({ params, body }) => userStore.renameScreen(params.id!, body as S["SavedScreenRename"])),
  user("delete", "/api/screens/:id", ({ params, url }) => userStore.deleteScreen(params.id!, confirmOf(url))),
  user("post", "/api/screens/:id/duplicate", ({ params }) => userStore.duplicateScreen(params.id!)),
  user("get", "/api/screens/:id/runs", ({ params }) => userStore.listRuns(params.id!)),
  user("post", "/api/screens/:id/runs", ({ params }) => userStore.runScreen(params.id!)),
  user("get", "/api/screens/:id/diff", ({ params }) => userStore.diff(params.id!)),

  user("get", "/api/watchlists", () => userStore.listWatchlists()),
  user("post", "/api/watchlists", ({ body }) => userStore.createWatchlist(body as S["WatchlistIn"])),
  user("get", "/api/watchlists/:id", ({ params }) => userStore.getWatchlist(params.id!)),
  user("patch", "/api/watchlists/:id", ({ params, body }) => userStore.renameWatchlist(params.id!, body as S["WatchlistIn"])),
  user("delete", "/api/watchlists/:id", ({ params, url }) => userStore.deleteWatchlist(params.id!, confirmOf(url))),
  user("post", "/api/watchlists/:id/items", ({ params, body }) => userStore.addItem(params.id!, body as S["WatchlistItemIn"])),
  user("patch", "/api/watchlists/:id/items/:ticker", ({ params, body }) => userStore.noteItem(params.id!, params.ticker!, body as S["WatchlistItemNote"])),
  user("delete", "/api/watchlists/:id/items/:ticker", ({ params }) => userStore.removeItem(params.id!, params.ticker!)),
];

// "*/api/..." matches whatever base URL the client uses (NEXT_PUBLIC_GLINT_API_URL).
export const handlers: HttpHandler[] = [
  ...userHandlers,
  http.get("*/api/health", async () => (await gate()) ?? HttpResponse.json<S["HealthResponse"]>({ build_id: buildId, status: "ok" })),

  // Fictional calls (WT-28). The mock holds the transcripts and reads of two companies, so the
  // list is cut to the calls it can open; the JSON loads only when a calls route is asked.
  http.get("*/api/calls", async () => {
    const blocked = await gate();
    if (blocked) return blocked;
    const [list, detail] = await Promise.all([import("../../mocks/calls.json"), import("../../mocks/calls_detail.json")]);
    const have = detail.default as Record<string, unknown>;
    return HttpResponse.json({ build_id: buildId, calls: list.default.calls.filter((c) => c.id in have) });
  }),

  http.get("*/api/calls/:id/stress", async ({ params }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const all = (await import("../../mocks/calls_stress.json")).default as unknown as Record<string, S["StressResponse"]>;
    return all[String(params.id)] ? HttpResponse.json(all[String(params.id)]) : error(404, "NOT_FOUND", `no call ${String(params.id)}`);
  }),

  http.get("*/api/calls/:id", async ({ params }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const all = (await import("../../mocks/calls_detail.json")).default as unknown as Record<string, S["CallResponse"]>;
    return all[String(params.id)] ? HttpResponse.json(all[String(params.id)]) : error(404, "NOT_FOUND", `no call ${String(params.id)}`);
  }),

  // Daily bars (WT-20) for SPY and the first synthetic tickers the fixture writes; loaded on demand.
  http.get("*/api/prices/:ticker", async ({ params }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const all = (await import("../../mocks/prices.json")).default.tickers as unknown as Record<string, S["PricesResponse"]>;
    const hit = all[String(params.ticker).toUpperCase()];
    return hit ? HttpResponse.json(hit) : error(404, "UNKNOWN_TICKER", `no prices for ${String(params.ticker)} in the mock`);
  }),

  // Annual report text (WT-45): one real filing, the Apple 10-K the engine's tests use. Every other
  // ticker in the mock is synthetic and has no filing; the answer says so.
  http.get("*/api/filings/:ticker/text", async ({ params }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const ticker = String(params.ticker).toUpperCase();
    const all = (await import("../../mocks/filing_text.json")).default as unknown as Record<string, S["FilingTextResponse"]>;
    return HttpResponse.json<S["FilingTextResponse"]>(
      all[ticker] ?? { build_id: buildId, ticker, filing: null, null_reason: "synthetic_build", message: "Synthetic companies have no filings." },
    );
  }),

  // Valuation (WT-25, WT-53). The ranges and the default case are the engine's own answers
  // (web/mocks/valuation_*.json). A DCF on other assumptions is the browser's port of the engine's
  // method (mocks/dcf.ts), pinned to engine-computed cases by dcf.test.ts. Nothing is stored.
  http.get("*/api/valuation/config", async () => {
    const blocked = await gate();
    if (blocked) return blocked;
    return HttpResponse.json((await import("../../mocks/valuation_config.json")).default);
  }),

  http.get("*/api/valuation/:ticker/comps", async ({ params }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const all = (await import("../../mocks/valuation_comps.json")).default as unknown as Record<string, S["CompsResponse"]>;
    const hit = all[String(params.ticker).toUpperCase()];
    return hit ? HttpResponse.json(hit) : error(404, "UNKNOWN_TICKER", `The mock has comps for its first 25 companies only, not ${String(params.ticker)}`);
  }),

  http.get("*/api/valuation/:ticker/dcf", async ({ params }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const all = (await import("../../mocks/valuation_dcf.json")).default as unknown as Record<string, S["DcfResponse"]>;
    const hit = all[String(params.ticker).toUpperCase()];
    return hit ? HttpResponse.json(hit) : error(404, "UNKNOWN_TICKER", `The mock has a DCF for its first 25 companies only, not ${String(params.ticker)}`);
  }),

  http.post("*/api/valuation/:ticker/dcf", async ({ params, request }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const all = (await import("../../mocks/valuation_dcf.json")).default as unknown as Record<string, S["DcfResponse"]>;
    const base = all[String(params.ticker).toUpperCase()];
    if (!base) return error(404, "UNKNOWN_TICKER", `The mock has a DCF for its first 25 companies only, not ${String(params.ticker)}`);
    const config = (await import("../../mocks/valuation_config.json")).default as unknown as S["DcfConfigResponse"];
    try {
      return HttpResponse.json(mockDcf(base, (await request.json()) as S["DcfRequest"], config));
    } catch (e) {
      if (e instanceof AssumptionError) return HttpResponse.json<S["ErrorResponse"]>({ build_id: buildId, error: "INVALID_REQUEST", message: e.message, path: ["body", "assumptions"] }, { status: 422 });
      throw e;
    }
  }),

  // Research reports (WT-29): the plain reports the fixture writes for the first synthetic tickers.
  http.get("*/api/research/:ticker", async ({ params }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const all = (await import("../../mocks/research.json")).default as unknown as Record<string, S["ResearchResponse"]>;
    return HttpResponse.json<S["ResearchResponse"]>(all[String(params.ticker).toUpperCase()] ?? { build_id: buildId, report: null });
  }),

  // Making a report is the engine's work: mock mode holds plain reports for its first companies only.
  http.post("*/api/research/:ticker", async ({ request }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const body = (await request.json().catch(() => null)) as { no_llm?: boolean } | null;
    // A written report is a model run (WT-53): mock mode never calls one, whatever the meter shows.
    if (body?.no_llm === false) return error(422, "INVALID_REQUEST", "Mock mode never calls a model, so it can't write a report. Run the API on a build with a model key to try it.");
    return error(422, "INVALID_REQUEST", "Mock mode can't make a report: it holds sample reports for its first 25 companies only.");
  }),

  // One stored report by its id (WT-29): the pitch page reads its report this way.
  http.get("*/api/research/reports/:id", async ({ params }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const id = String(params.id);
    const all = (await import("../../mocks/research.json")).default as unknown as Record<string, S["ResearchResponse"]>;
    const hit = Object.values(all).find((r) => r.report?.id === id);
    return hit ? HttpResponse.json(hit) : error(404, "NOT_FOUND", `No report '${id}'`);
  }),

  // Pitches (WT-32): the long and short pitch the engine makes from the first synthetic report.
  // Making one in mock mode returns the sample for that side; nothing is stored anywhere.
  http.get("*/api/pitches", async () => {
    const blocked = await gate();
    if (blocked) return blocked;
    return HttpResponse.json(((await import("../../mocks/pitch.json")).default as unknown as PitchMock).list);
  }),

  http.get("*/api/pitches/:id", async ({ params }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const id = String(params.id);
    const hit = ((await import("../../mocks/pitch.json")).default as unknown as PitchMock).pitches[id];
    return hit ? HttpResponse.json(hit) : error(404, "NOT_FOUND", `No pitch '${id}'`);
  }),

  http.post("*/api/pitches", async ({ request }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const body = (await request.json()) as S["PitchRequest"];
    const all = Object.values(((await import("../../mocks/pitch.json")).default as unknown as PitchMock).pitches);
    const hit = all.find((p) => p.pitch.report_id === body.report_id && p.pitch.direction === body.direction);
    return hit ? HttpResponse.json(hit) : error(404, "NOT_FOUND", "The mock has sample pitches for its first company only.");
  }),

  // The agent room (WT-33): one recorded debate, replayed by the engine into web/mocks/room.json.
  // A decision made in mock mode lives in this tab's memory only: nothing is ordered anywhere.
  http.get("*/api/room/debates", async () => {
    const blocked = await gate();
    if (blocked) return blocked;
    const room = (await import("../../mocks/room.json")).default as unknown as RoomMock;
    return HttpResponse.json({ ...room.debates, debates: room.debates.debates.map((d) => ({ ...d, status: decided.get(d.id)?.debate.status ?? d.status })) });
  }),

  http.get("*/api/room/debates/:id", async ({ params }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const id = String(params.id);
    const room = (await import("../../mocks/room.json")).default as unknown as RoomMock;
    const hit = decided.get(id) ?? room.debate[id];
    return hit ? HttpResponse.json(hit) : error(404, "NOT_FOUND", `No debate '${id}'`);
  }),

  http.post("*/api/room/decisions/:id", async ({ params, request }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const id = String(params.id);
    const room = (await import("../../mocks/room.json")).default as unknown as RoomMock;
    const hit = decided.get(id) ?? room.debate[id];
    if (!hit) return error(404, "NOT_FOUND", `No debate '${id}'`);
    if (hit.debate.status !== "awaiting_decision") return error(422, "INVALID_REQUEST", "This debate isn't waiting for a decision.");
    const body = (await request.json()) as S["DecisionRequest"];
    // The engine's rule: approve at any size up to the checked size (the latest proposal, within
    // every limit); a size under the portfolio manager's is recorded as a resize.
    const turns = [...hit.debate.turns].sort((a, b) => a.order - b.order);
    const size = (agent: S["AgentRole"]) => turns.filter((t) => t.agent === agent).at(-1)?.output?.size as number | undefined;
    const check = hit.debate.checks.at(-1);
    const checked = Math.min(size("analyst") ?? 0, check?.max_size ?? 0);
    const pm = Math.min(size("pm") ?? checked, checked);
    const asked = body.size ?? pm;
    if (body.outcome === "approve" && asked > checked + 1e-9) return error(422, "INVALID_REQUEST", "That size is past the checked size.");
    const triggers = (turns.filter((t) => t.agent === "pm").at(-1)?.output?.exit_triggers ?? []) as { kind: string; threshold: number }[];
    const next: S["DebateResponse"] = {
      ...hit,
      debate: {
        ...hit.debate,
        status: "decided",
        decision: {
          mode: "human",
          actor: "you",
          outcome: body.outcome === "reject" ? "reject" : asked < pm - 1e-9 ? "resize" : "approve",
          size: body.outcome === "reject" ? null : asked,
          reason: body.reason ?? null,
          exit_triggers: body.outcome === "reject" ? [] : triggers.map((t) => `${t.kind}:${t.threshold}`),
          created_at: hit.debate.created_at,
        },
      },
    };
    decided.set(id, next);
    return HttpResponse.json<S["DecisionResponse"]>(next);
  }),

  // The paper fund (WT-26): the illustrative fund the fixture writes. Read-only in mock mode,
  // except ?mock=fresh, a first run with no fund until "Start the paper fund" (WT-52).
  http.get("*/api/fund/positions", async () => (await gate()) ?? noFund() ?? HttpResponse.json((await import("../../mocks/fund_positions.json")).default)),
  http.get("*/api/fund/nav", async () => (await gate()) ?? noFund() ?? HttpResponse.json((await import("../../mocks/fund_nav.json")).default)),
  http.get("*/api/fund/ledger", async () => (await gate()) ?? noFund() ?? HttpResponse.json((await import("../../mocks/fund_ledger.json")).default)),
  http.post("*/api/fund/init", async () => {
    const blocked = await gate();
    if (blocked) return blocked;
    // As the engine answers: one fund per owner. Only the first-run scenario has none.
    if (!noFundYet()) return error(422, "INVALID_REQUEST", "The fund 'Illustrative paper fund (synthetic data)' was started on 2025-07-18; v1 runs one fund");
    startFreshFund();
    return HttpResponse.json((await import("../../mocks/fund.json")).default);
  }),
  http.get("*/api/fund/mandate", async () => {
    const blocked = await gate();
    if (blocked) return blocked;
    const none = noFund();
    if (none) return none;
    if (mandate) return HttpResponse.json<S["MandateResponse"]>({ build_id: buildId, mandate });
    // The mandate in force is the ledger's latest mandate_version event (the fixture writes no separate file).
    const [fund, ledger] = await Promise.all([import("../../mocks/fund.json"), import("../../mocks/fund_ledger.json")]);
    const event = [...ledger.default.events].reverse().find((e) => e.event_type === "mandate_version");
    if (!event) return error(404, "NOT_FOUND", "no mandate in the mock ledger");
    const payload = event.payload as unknown as { version: number; limits: S["MandateLimits"] };
    return HttpResponse.json<S["MandateResponse"]>({ build_id: buildId, mandate: { fund_id: fund.default.fund.id, version: payload.version, limits: payload.limits, created_at: event.created_at } });
  }),
  // A change is a new version, kept for this tab (mock mode only). The engine's rule: every
  // limit set, and no shorts.
  http.put("*/api/fund/mandate", async ({ request }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const none = noFund();
    if (none) return none;
    const limits = (await request.json()) as S["MandateLimits"];
    if (limits.allow_shorts) return error(422, "INVALID_REQUEST", "mandate refused: shorts are not allowed in fund v1");
    if (limits.stale_price_max_sessions === null) return error(422, "INVALID_REQUEST", "mandate refused: the stale price limit must be set");
    const [fund, ledger] = await Promise.all([import("../../mocks/fund.json"), import("../../mocks/fund_ledger.json")]);
    const first = [...ledger.default.events].reverse().find((e) => e.event_type === "mandate_version")?.payload as unknown as { version: number } | undefined;
    mandate = { fund_id: fund.default.fund.id, version: (mandate?.version ?? first?.version ?? 0) + 1, limits, created_at: new Date().toISOString() };
    return HttpResponse.json<S["MandateResponse"]>({ build_id: buildId, mandate });
  }),

  // Month-to-date model spend (WT-21): what the recorded sample debate cost, from the engine.
  http.get("*/api/usage", async () => {
    const blocked = await gate();
    if (blocked) return blocked;
    return HttpResponse.json(((await import("../../mocks/room.json")).default as unknown as { usage: S["UsageResponse"] }).usage);
  }),

  http.get("*/api/fund", async () => {
    const blocked = await gate();
    if (blocked) return blocked;
    if (noFundYet()) return HttpResponse.json<S["FundResponse"]>({ build_id: buildId, fund: null, summary: null });
    return HttpResponse.json((await import("../../mocks/fund.json")).default);
  }),

  http.get("*/api/meta", async () => (await gate()) ?? HttpResponse.json<S["MetaResponse"]>(data.meta)),

  http.get("*/api/metrics", async () => (await gate()) ?? HttpResponse.json<S["MetricsResponse"]>({ build_id: buildId, metrics: data.metrics })),

  http.get("*/api/sectors", async () => (await gate()) ?? HttpResponse.json(mockSectors(data))),

  http.get("*/api/presets", async () => {
    const blocked = await gate();
    if (blocked) return blocked;
    const presets = await mockPresets();
    return HttpResponse.json<S["PresetListResponse"]>({
      build_id: buildId,
      presets: presets.map(({ id, name, summary, kind }) => ({ id, name, summary, kind })),
    });
  }),

  http.get("*/api/presets/:id", async ({ params }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const preset = (await mockPresets()).find((p) => p.id === params.id);
    return preset
      ? HttpResponse.json<S["PresetResponse"]>({ build_id: buildId, preset })
      : error(404, "UNKNOWN_PRESET", `No preset "${String(params.id)}".`);
  }),

  http.post("*/api/screen", async ({ request }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const screen = (await request.json()) as Screen;
    return HttpResponse.json(mockScreen(data, screen, { empty: readScenario() === "empty" }));
  }),

  http.post("*/api/screen/export", async ({ request }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const screen = (await request.json()) as Screen;
    const res = mockScreen(data, screen, { empty: readScenario() === "empty" });
    const slug = screen.name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "screen";
    const date = (data.meta.as_of.prices ?? "synthetic").slice(0, 10);
    return new HttpResponse(mockCsv(res, screen), {
      headers: {
        "Content-Type": "text/csv; charset=utf-8",
        "Content-Disposition": `attachment; filename="glint-${slug}-${date}.csv"`,
      },
    });
  }),

  http.get("*/api/distribution", async ({ request }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const url = new URL(request.url);
    const metric = url.searchParams.get("metric") ?? "";
    if (!data.metrics.some((m) => m.id === metric)) return error(404, "UNKNOWN_METRIC", `No metric "${metric}".`);
    const within = (url.searchParams.get("within") ?? "universe") as S["Within"];
    const sector = (url.searchParams.get("sector") || null) as S["Sector"] | null;
    return HttpResponse.json(mockDistribution(data, metric, within, sector));
  }),

  http.get("*/api/search", async ({ request }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    return HttpResponse.json(mockSearch(data, new URL(request.url).searchParams.get("q") ?? ""));
  }),

  http.get("*/api/snapshot/meta", async () => (await gate()) ?? HttpResponse.json(mockSnapshot(data).meta)),

  http.get("*/api/snapshot/values", async () => {
    const blocked = await gate();
    if (blocked) return blocked;
    return new HttpResponse(mockSnapshot(data).body, {
      headers: { "Content-Type": "application/octet-stream", "X-Glint-Build": buildId ?? "" },
    });
  }),

  http.get("*/api/companies/:ticker/history", async ({ params, request }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const ticker = String(params.ticker);
    const metric = new URL(request.url).searchParams.get("metric") ?? "";
    const row = data.rows.find((x) => x.ticker.toUpperCase() === ticker.toUpperCase());
    if (!row) return error(404, "UNKNOWN_TICKER", `No company "${ticker}".`);
    return HttpResponse.json<S["HistoryResponse"]>({ build_id: buildId, ticker: row.ticker, metric, points: mockHistoryPoints(data, row.cik, metric) });
  }),

  http.get("*/api/companies/:ticker", async ({ params, request }) => {
    const blocked = await gate();
    if (blocked) return blocked;
    const encoded = new URL(request.url).searchParams.get("screen");
    const screen = encoded ? decodeScreen(encoded) : null;
    if (encoded && !screen) return error(422, "INVALID_SCREEN", "screen is not lz-string compressed Screen JSON");
    const company = mockCompany(data, String(params.ticker), screen);
    return company ? HttpResponse.json(company) : error(404, "UNKNOWN_TICKER", `No company "${String(params.ticker)}".`);
  }),
];
