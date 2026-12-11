"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { decodeSnapshot, type Store } from "@/lib/data/snapshot";
import { encodeScreen } from "@/lib/screen/codec";
import type { Screen, Sector } from "@/lib/screen/types";
import { api, ApiError, unwrap, unwrapEmpty } from "./client";
import type { components } from "./types";

type Within = components["schemas"]["Within"];

// Build-scoped data changes once a day at most: keep it fresh for the session.
const STATIC = { staleTime: Infinity } as const;

export const queryKeys = {
  meta: ["meta"] as const,
  metrics: ["metrics"] as const,
  sectors: ["sectors"] as const,
  presets: ["presets"] as const,
  preset: (id: string) => ["preset", id] as const,
  screen: (s: Screen) => ["screen", s] as const,
  distribution: (metric: string, within: Within, sector: Sector | null) => ["distribution", metric, within, sector] as const,
  search: (q: string) => ["search", q] as const,
  company: (ticker: string, screen: string | null) => ["company", ticker, screen] as const,
  history: (ticker: string, metric: string) => ["history", ticker, metric] as const,
  snapshot: ["snapshot"] as const,
  prices: (ticker: string) => ["prices", ticker] as const,
  research: (ticker: string) => ["research", ticker] as const,
  fund: ["fund"] as const,
  fundPositions: ["fund", "positions"] as const,
  fundNav: ["fund", "nav"] as const,
  fundLedger: ["fund", "ledger"] as const,
  fundMandate: ["fund", "mandate"] as const,
  debates: ["room", "debates"] as const,
  debate: (id: string) => ["room", "debate", id] as const,
  filingText: (ticker: string) => ["filing-text", ticker] as const,
  savedScreens: ["saved-screens"] as const,
  screenRuns: (id: string) => ["saved-screens", id, "runs"] as const,
  screenDiff: (id: string) => ["saved-screens", id, "diff"] as const,
  watchlists: ["watchlists"] as const,
  usage: ["usage"] as const,
  report: (id: string) => ["research-report", id] as const,
  pitches: ["pitches"] as const,
  pitch: (id: string) => ["pitch", id] as const,
  calls: ["calls"] as const,
  call: (id: string) => ["call", id] as const,
  callStress: (id: string) => ["call-stress", id] as const,
  nebulaOptions: ["nebula", "options"] as const,
  conversations: ["nebula", "conversations"] as const,
  conversation: (id: string) => ["nebula", "conversation", id] as const,
};

export function useMeta() {
  return useQuery({ queryKey: queryKeys.meta, queryFn: () => unwrap(api.GET("/api/meta")), ...STATIC });
}

export function useMetrics() {
  return useQuery({ queryKey: queryKeys.metrics, queryFn: () => unwrap(api.GET("/api/metrics")), ...STATIC });
}

export function useSectors() {
  return useQuery({ queryKey: queryKeys.sectors, queryFn: () => unwrap(api.GET("/api/sectors")), ...STATIC });
}

export function usePresets() {
  return useQuery({ queryKey: queryKeys.presets, queryFn: () => unwrap(api.GET("/api/presets")), ...STATIC });
}

export function usePreset(id: string | null) {
  return useQuery({
    queryKey: queryKeys.preset(id ?? ""),
    queryFn: () => unwrap(api.GET("/api/presets/{preset_id}", { params: { path: { preset_id: id ?? "" } } })),
    enabled: id !== null,
    ...STATIC,
  });
}

/** Runs a screen. While a new one loads, the previous response stays (dimmed by the UI). */
export function useScreen(screen: Screen | null) {
  return useQuery({
    queryKey: queryKeys.screen(screen as Screen),
    queryFn: () => unwrap(api.POST("/api/screen", { body: screen as Screen })),
    enabled: screen !== null,
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });
}

export function useDistribution(metric: string | null, within: Within = "universe", sector: Sector | null = null) {
  return useQuery({
    queryKey: queryKeys.distribution(metric ?? "", within, sector),
    queryFn: () =>
      unwrap(api.GET("/api/distribution", { params: { query: { metric: metric ?? "", within, sector } } })),
    enabled: metric !== null,
    ...STATIC,
  });
}

export function useSearch(q: string) {
  const query = q.trim();
  return useQuery({
    queryKey: queryKeys.search(query),
    queryFn: () => unwrap(api.GET("/api/search", { params: { query: { q: query } } })),
    enabled: query.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });
}

/** One company (SPEC §2.9). With a screen that has filters, the API adds `why_passed`. */
export function useCompany(ticker: string | null, screen: Screen | null = null) {
  const encoded = screen && (screen.filters?.children?.length ?? 0) > 0 ? encodeScreen(screen) : null;
  return useQuery({
    queryKey: queryKeys.company(ticker ?? "", encoded),
    queryFn: () =>
      unwrap(
        api.GET("/api/companies/{ticker}", {
          params: { path: { ticker: ticker ?? "" }, query: encoded ? { screen: encoded } : undefined },
        }),
      ),
    enabled: ticker !== null,
    // Same company, new screen: keep showing it while why_passed refreshes.
    placeholderData: (prev, prevQuery) => (prevQuery?.queryKey[1] === ticker ? prev : undefined),
    ...STATIC,
  });
}

export function useHistory(ticker: string | null, metric: string) {
  return useQuery({
    queryKey: queryKeys.history(ticker ?? "", metric),
    queryFn: () =>
      unwrap(
        api.GET("/api/companies/{ticker}/history", {
          params: { path: { ticker: ticker ?? "" }, query: { metric } },
        }),
      ),
    enabled: ticker !== null,
    ...STATIC,
  });
}

/** CSV export (SPEC §2.12). The filename comes from Content-Disposition when the API sends one. */
export async function exportScreen(screen: Screen): Promise<{ blob: Blob; filename: string }> {
  let res;
  try {
    res = await api.POST("/api/screen/export", { body: screen, parseAs: "blob" });
  } catch {
    throw new ApiError("network", null, null, "Can't reach the API to export.");
  }
  if (!res.response.ok || !(res.data instanceof Blob)) {
    throw new ApiError("http", res.response.status, null, `Export failed: ${res.response.status}`);
  }
  const cd = res.response.headers.get("content-disposition") ?? "";
  const match = /filename="?([^";]+)"?/.exec(cd);
  return { blob: res.data, filename: match?.[1] ?? fallbackFilename(screen.name) };
}

export function fallbackFilename(name: string, today = new Date()): string {
  const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "screen";
  return `glint-${slug}-${today.toISOString().slice(0, 10)}.csv`;
}

/**
 * The build's metric values as columns, for the live preview (docs/interaction-architecture.md).
 * Fetched once per build (both requests carry ?build= so the browser can cache them for good).
 * Until it arrives, or if it fails, the screener runs on /api/screen alone.
 */
export function useSnapshot() {
  return useQuery<Store>({
    queryKey: queryKeys.snapshot,
    queryFn: async () => {
      const meta = await unwrap(api.GET("/api/snapshot/meta"));
      const build = meta.build_id ?? undefined;
      const res = await api.GET("/api/snapshot/values", { params: { query: { build } }, parseAs: "arrayBuffer" });
      if (!res.response.ok || !(res.data instanceof ArrayBuffer)) {
        throw new ApiError("http", res.response.status, null, `Snapshot values: ${res.response.status}`);
      }
      const served = res.response.headers.get("X-Glint-Build");
      if (served && build && served !== build) throw new ApiError("http", 409, null, "The build changed while loading; reload to pick up the new one.");
      return decodeSnapshot(meta, res.data);
    },
    ...STATIC,
    retry: 1,
  });
}


/** Every fictional call, newest data per build (WT-28). */
export function useCalls() {
  return useQuery({ queryKey: queryKeys.calls, queryFn: () => unwrap(api.GET("/api/calls")), ...STATIC });
}

/** One fictional call: participants and the transcript's turns. */
export function useCall(id: string) {
  return useQuery({ queryKey: queryKeys.call(id), queryFn: () => unwrap(api.GET("/api/calls/{call_id}", { params: { path: { call_id: id } } })), ...STATIC });
}

/** The stress read of one call: rates, percentiles, evidence spans, question labels. No model runs on read. */
export function useCallStress(id: string) {
  return useQuery({
    queryKey: queryKeys.callStress(id),
    queryFn: () => unwrap(api.GET("/api/calls/{call_id}/stress", { params: { path: { call_id: id } } })),
    ...STATIC,
  });
}

/** Daily bars for one ticker from the build (tier 2, labelled). SPY is the comparison. */
export function usePrices(ticker: string | null) {
  return useQuery({
    queryKey: queryKeys.prices(ticker ?? ""),
    queryFn: () => unwrap(api.GET("/api/prices/{ticker}", { params: { path: { ticker: ticker ?? "" } } })),
    enabled: ticker !== null,
    ...STATIC,
  });
}

/** The latest saved research report for a ticker (null when none exists). Reading never calls a model. */
export function useResearch(ticker: string) {
  return useQuery({ queryKey: queryKeys.research(ticker), queryFn: () => unwrap(api.GET("/api/research/{ticker}", { params: { path: { ticker } } })), ...STATIC });
}

/** The paper fund and its summary at the last session (both null before `glint fund init`). */
export function useFund() {
  return useQuery({ queryKey: queryKeys.fund, queryFn: () => unwrap(api.GET("/api/fund")), ...STATIC });
}

export function useFundPositions(enabled = true) {
  return useQuery({ queryKey: queryKeys.fundPositions, queryFn: () => unwrap(api.GET("/api/fund/positions")), enabled, ...STATIC });
}

/** Fund value and SPY's close per session. */
export function useFundNav(enabled = true) {
  return useQuery({ queryKey: queryKeys.fundNav, queryFn: () => unwrap(api.GET("/api/fund/nav")), enabled, ...STATIC });
}

/** The hash-chained ledger, oldest first, with whether the chain verifies. */
export function useFundLedger(enabled = true) {
  return useQuery({ queryKey: queryKeys.fundLedger, queryFn: () => unwrap(api.GET("/api/fund/ledger")), enabled, ...STATIC });
}

export function useFundMandate(enabled = true) {
  return useQuery({ queryKey: queryKeys.fundMandate, queryFn: () => unwrap(api.GET("/api/fund/mandate")), enabled, ...STATIC });
}

/** Every debate, newest first. */
export function useDebates() {
  return useQuery({ queryKey: queryKeys.debates, queryFn: () => unwrap(api.GET("/api/room/debates")), ...STATIC });
}

/**
 * One debate: its turns (shown only after they pass grounding), mandate checks and decision.
 * While it is running the page asks again every two seconds; a finished debate is read once.
 */
export function useDebate(id: string) {
  return useQuery({
    queryKey: queryKeys.debate(id),
    queryFn: () => unwrap(api.GET("/api/room/debates/{debate_id}", { params: { path: { debate_id: id } } })),
    ...STATIC,
    refetchInterval: (q) => (q.state.data?.debate.status === "running" ? 2000 : false),
  });
}

/** Your decision on a debate. The engine checks the mandate again before anything is ordered. */
export function useDecide(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: components["schemas"]["DecisionRequest"]) => unwrap(api.POST("/api/room/decisions/{debate_id}", { params: { path: { debate_id: id } }, body })),
    onSuccess: (res) => {
      client.setQueryData(queryKeys.debate(id), res);
      void client.invalidateQueries({ queryKey: queryKeys.debates });
      void client.invalidateQueries({ queryKey: queryKeys.fund });
    },
  });
}

/** The latest annual report's sections and verbatim excerpts, from documents already fetched. Never fetches. */
export function useFilingText(ticker: string) {
  return useQuery({ queryKey: queryKeys.filingText(ticker), queryFn: () => unwrap(api.GET("/api/filings/{ticker}/text", { params: { path: { ticker } } })), ...STATIC });
}

/** One stored research report by its id (the report a pitch was made from). Never calls a model. */
export function useReport(id: string | undefined) {
  return useQuery({
    queryKey: queryKeys.report(id ?? ""),
    queryFn: () => unwrap(api.GET("/api/research/reports/{report_id}", { params: { path: { report_id: id! } } })),
    enabled: !!id,
    ...STATIC,
  });
}

/** Every pitch, newest first. */
export function usePitches() {
  return useQuery({ queryKey: queryKeys.pitches, queryFn: () => unwrap(api.GET("/api/pitches")), ...STATIC });
}

export function usePitch(id: string) {
  return useQuery({ queryKey: queryKeys.pitch(id), queryFn: () => unwrap(api.GET("/api/pitches/{pitch_id}", { params: { path: { pitch_id: id } } })), ...STATIC });
}

/** Make a pitch from a stored report. Code picks the figures and the size; no model is called. */
export function useMakePitch() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: components["schemas"]["PitchRequest"]) => unwrap(api.POST("/api/pitches", { body })),
    onSuccess: (res) => {
      client.setQueryData(queryKeys.pitch(res.pitch.id), res);
      void client.invalidateQueries({ queryKey: queryKeys.pitches });
    },
  });
}

// --- Saved screens and watchlists (WT-12 routes, WT-51 pages) ---------------------------------

/** Every saved screen with its latest run. The API runs each on the current build first. */
export function useSavedScreens() {
  return useQuery({ queryKey: queryKeys.savedScreens, queryFn: () => unwrap(api.GET("/api/screens")), ...STATIC });
}

/** One saved screen's runs, newest first. */
export function useScreenRuns(id: string | null) {
  return useQuery({ queryKey: queryKeys.screenRuns(id ?? ""), queryFn: () => unwrap(api.GET("/api/screens/{screen_id}/runs", { params: { path: { screen_id: id! } } })), enabled: !!id, ...STATIC });
}

/** Who entered and who left between the latest run and the one before, with the filter responsible. */
export function useScreenDiff(id: string | null) {
  return useQuery({ queryKey: queryKeys.screenDiff(id ?? ""), queryFn: () => unwrap(api.GET("/api/screens/{screen_id}/diff", { params: { path: { screen_id: id! } } })), enabled: !!id, ...STATIC });
}

export function useSaveScreen() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: components["schemas"]["SavedScreenIn"]) => unwrap(api.POST("/api/screens", { body })),
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.savedScreens }),
  });
}

/** Delete a saved screen. The API wants its exact name back as confirmation. */
export function useDeleteScreen() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) => unwrapEmpty(api.DELETE("/api/screens/{screen_id}", { params: { path: { screen_id: id }, query: { confirm: name } } })),
    onSuccess: (_, { id }) => {
      // Its runs and diff are gone with it: drop them so nothing asks for a deleted screen.
      client.removeQueries({ queryKey: queryKeys.screenRuns(id) });
      client.removeQueries({ queryKey: queryKeys.screenDiff(id) });
      void client.invalidateQueries({ queryKey: queryKeys.savedScreens, exact: true });
    },
  });
}

export function useWatchlists() {
  return useQuery({ queryKey: queryKeys.watchlists, queryFn: () => unwrap(api.GET("/api/watchlists")), ...STATIC });
}

export function useCreateWatchlist() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (name: string) => unwrap(api.POST("/api/watchlists", { body: { name } })),
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.watchlists }),
  });
}

export function useAddWatchlistItem() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ticker }: { id: string; ticker: string }) => unwrap(api.POST("/api/watchlists/{watchlist_id}/items", { params: { path: { watchlist_id: id } }, body: { ticker } })),
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.watchlists }),
  });
}

export function useRemoveWatchlistItem() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ticker }: { id: string; ticker: string }) => unwrap(api.DELETE("/api/watchlists/{watchlist_id}/items/{ticker}", { params: { path: { watchlist_id: id, ticker } } })),
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.watchlists }),
  });
}

// --- Settings (WT-51) -------------------------------------------------------------------------

/** Month-to-date model spend against the budget. Reads the meter; never calls a model. */
export function useUsage() {
  return useQuery({ queryKey: queryKeys.usage, queryFn: () => unwrap(api.GET("/api/usage")), ...STATIC });
}

/** Set new mandate limits. A change is a new version; nothing is edited in place. */
export function usePutMandate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: components["schemas"]["MandateLimits"]) => unwrap(api.PUT("/api/fund/mandate", { body })),
    onSuccess: (res) => {
      client.setQueryData(queryKeys.fundMandate, res);
      void client.invalidateQueries({ queryKey: queryKeys.fund });
    },
  });
}

// --- First steps without the terminal (WT-50) -------------------------------------------------

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/**
 * Make the plain research report for a company: the figures with their sources, no model
 * (`no_llm`), so it costs nothing. The API answers with a job; this waits for it.
 */
export function useMakePlainReport(ticker: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const started = await unwrap(api.POST("/api/research/{ticker}", { params: { path: { ticker } }, body: { no_llm: true } }));
      let job = started.job;
      for (let i = 0; i < 240 && (job.status === "queued" || job.status === "running"); i++) {
        await sleep(500);
        job = (await unwrap(api.GET("/api/jobs/{job_id}", { params: { path: { job_id: job.id } } }))).job;
      }
      if (job.status !== "done") throw new Error(job.error ?? "The report is taking longer than expected. Reload in a moment.");
      return job;
    },
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.research(ticker) }),
  });
}

/** Start the paper fund at the build's last session, with the config's capital and mandate. */
export function useStartFund() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/fund/init", { body: { name: "Paper fund" } })),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["fund"] }),
  });
}

// --- Saved work: rename, notes, delete, export and import (WT-12 routes) ----------------------

export function useRenameScreen() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) => unwrap(api.PATCH("/api/screens/{screen_id}", { params: { path: { screen_id: id } }, body: { name } })),
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.savedScreens, exact: true }),
  });
}

export function useRenameWatchlist() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) => unwrap(api.PATCH("/api/watchlists/{watchlist_id}", { params: { path: { watchlist_id: id } }, body: { name } })),
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.watchlists }),
  });
}

/** Delete a watchlist. The API wants its exact name back as confirmation. */
export function useDeleteWatchlist() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) => unwrapEmpty(api.DELETE("/api/watchlists/{watchlist_id}", { params: { path: { watchlist_id: id }, query: { confirm: name } } })),
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.watchlists }),
  });
}

/** Set or clear the note on one company of a watchlist. */
export function useNoteWatchlistItem() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ticker, note }: { id: string; ticker: string; note: string | null }) => unwrap(api.PATCH("/api/watchlists/{watchlist_id}/items/{ticker}", { params: { path: { watchlist_id: id, ticker } }, body: { note } })),
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.watchlists }),
  });
}

/** Every saved screen as one portable file's content (names and filters; no ids, no runs). */
export function useExportScreens() {
  return useMutation({ mutationFn: async () => (await unwrap(api.GET("/api/screens/export"))).export });
}

/** Add the screens in an exported file. An import always creates new screens. */
export function useImportScreens() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: components["schemas"]["SavedScreensExport"]) => unwrap(api.POST("/api/screens/import", { body })),
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.savedScreens, exact: true }),
  });
}

// --- Nebula's chat (WT-72, docs/nebula/CHAT.md) ------------------------------------------------
// Reading costs nothing. Sending a message is the only call here that can spend (CHAT.md C3, C5).

type ChatMessageIn = components["schemas"]["ChatMessageIn"];

/** The composer's two pickers (config/llm.yaml `chat`). */
export function useNebulaOptions() {
  return useQuery({ queryKey: queryKeys.nebulaOptions, queryFn: () => unwrap(api.GET("/api/nebula/options")), ...STATIC, retry: false });
}

/** Every chat, newest first; deleted ones are not listed. */
export function useConversations() {
  return useQuery({ queryKey: queryKeys.conversations, queryFn: () => unwrap(api.GET("/api/nebula/conversations")), staleTime: 30_000 });
}

/** Start a chat with its first message. The reply runs in the background; follow it with the chat's events. */
export function useStartConversation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: ChatMessageIn) => unwrap(api.POST("/api/nebula/conversations", { body })),
    onSuccess: (res) => {
      client.setQueryData(queryKeys.conversation(res.conversation.id), res);
      void client.invalidateQueries({ queryKey: queryKeys.conversations, exact: true });
    },
  });
}

/** Add a message to a chat. The chat goes with the message, and the answer is filed under the
 * chat it names, so a send still in flight when you open another chat lands where it was sent. */
export function useSendMessage() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: ChatMessageIn }) => unwrap(api.POST("/api/nebula/conversations/{conversation_id}/messages", { params: { path: { conversation_id: id } }, body })),
    onSuccess: (res) => {
      client.setQueryData(queryKeys.conversation(res.conversation.id), res);
      void client.invalidateQueries({ queryKey: queryKeys.conversations, exact: true });
    },
  });
}

export function useRenameConversation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) => unwrap(api.PATCH("/api/nebula/conversations/{conversation_id}", { params: { path: { conversation_id: id } }, body: { title } })),
    onSuccess: (res) => {
      client.setQueryData(queryKeys.conversation(res.conversation.id), res);
      void client.invalidateQueries({ queryKey: queryKeys.conversations, exact: true });
    },
  });
}

/** Delete a chat: it is hidden, not erased (CHAT.md C7). The API wants its exact title back. */
export function useDeleteConversation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) => unwrapEmpty(api.DELETE("/api/nebula/conversations/{conversation_id}", { params: { path: { conversation_id: id }, query: { confirm: title } } })),
    onSuccess: (_, { id }) => {
      client.removeQueries({ queryKey: queryKeys.conversation(id) });
      void client.invalidateQueries({ queryKey: queryKeys.conversations, exact: true });
    },
  });
}
