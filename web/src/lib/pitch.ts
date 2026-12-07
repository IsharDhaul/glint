// The pitch canvas's pure helpers (WT-47): which of a report's figures a slide shows, and the
// sizing in words. A pitch holds no numbers of its own: every figure is a claim from its report,
// and the size is the limit checker's.

import type { components } from "./api/types";
import { formatCount, formatFrac } from "./format";
import type { Claim, Report } from "./research";

type S = components["schemas"];
export type Pitch = S["Pitch"];
export type PitchSection = S["PitchSection"];
export type PitchSummary = S["PitchSummary"];
export type Direction = S["Direction"];

export const SIDE: Record<Direction, string> = { long: "Long", short: "Short" };

/** Figures a slide shows as tiles. */
export const SLIDE_TILES = 6;
/** Rows a slide's valuation panel shows. */
const PANEL_ROWS = 8;

/** What each slide's exhibit is, said under the section's name. Fixed text, the deck's own (deck.py). */
export const SUBTITLES: Record<string, string> = {
  thesis: "Growth, margins and returns",
  variant_view: "Against its peers",
  valuation: "What the price is paid for",
  risks: "Questions the filings raise",
  sizing: "What the mandate allows",
};

/** One line of the peer comparison: the company, its peers' median, and where it ranks among them. */
export type CompRow = { metric: string; company: Claim; median: Claim | null; percentile: Claim | null };

/**
 * One slide, laid out as the PowerPoint deck lays it out (engine/glint/pitch/deck.py): figures as
 * tiles, revenue by fiscal year as bars, the peer comparison, and a panel of rows (the DCF, or a
 * flag's evidence). `shown` is every claim on the slide, for the sources panel.
 */
export type Slide = {
  key: string;
  title: string;
  subtitle: string | null;
  section: PitchSection | null;
  tiles: Claim[];
  bars: Claim[];
  comps: CompRow[];
  rows: Claim[];
  shown: Claim[];
  more: number;
};

const kind = (c: Claim) => c.key.split(".")[0];
const byPeriod = (x: Claim, y: Claim) => (x.period_end ?? "").localeCompare(y.period_end ?? "");

function compRows(claims: Claim[]): CompRow[] {
  const groups = new Map<string, Partial<Record<"company" | "median" | "percentile", Claim>>>();
  for (const c of claims) {
    const [k, metric, part] = c.key.split(".");
    if (k !== "comps" || !metric || (part !== "company" && part !== "median" && part !== "percentile")) continue;
    groups.set(metric, { ...groups.get(metric), [part]: c });
  }
  return [...groups.entries()].flatMap(([metric, g]) => (g.company ? [{ metric, company: g.company, median: g.median ?? null, percentile: g.percentile ?? null }] : []));
}

function sectionSlide(section: PitchSection, report: Report): Slide {
  const byId = new Map(report.claims.map((c) => [c.id, c]));
  const claims = section.claim_ids.map((id) => byId.get(id)).filter((c): c is Claim => c !== undefined);
  const metrics = claims.filter((c) => kind(c) === "metric").slice(0, SLIDE_TILES);
  const revenue = claims.filter((c) => c.key.startsWith("history.revenue_ttm.")).sort(byPeriod);
  const s: Slide = { key: section.key, title: section.title, subtitle: SUBTITLES[section.key] ?? null, section, tiles: [], bars: [], comps: [], rows: [], shown: [], more: 0 };
  if (section.key === "thesis") {
    s.tiles = metrics;
    s.bars = revenue.length >= 2 ? revenue : [];
  } else if (section.key === "variant_view") {
    s.comps = compRows(claims);
  } else if (section.key === "valuation") {
    s.tiles = metrics;
    s.rows = claims.filter((c) => kind(c) === "dcf").slice(0, PANEL_ROWS);
  } else if (section.key === "risks") {
    s.tiles = metrics;
    s.rows = claims.filter((c) => kind(c) === "flag");
  } else if (section.key !== "sizing") {
    s.tiles = claims.slice(0, SLIDE_TILES);
  }
  s.shown = [...s.tiles, ...s.bars, ...s.comps.flatMap((r) => [r.company, r.median, r.percentile].filter((c): c is Claim => c !== null)), ...s.rows];
  s.more = claims.length - s.shown.length;
  return s;
}

/** The facts on the cover: the price, the size of the company and what it trades at. */
const COVER = ["metric.price", "metric.market_cap", "metric.pe_ttm"];

/**
 * The deck: the recommendation cover, then every section that has something to show. A section
 * with neither words nor figures is an argument nobody has written; it gets no slide and is
 * named in `unwritten`, as in the PowerPoint file.
 */
export function deck(pitch: Pitch, report: Report): { slides: Slide[]; unwritten: PitchSection[] } {
  const facts = COVER.map((k) => report.claims.find((c) => c.key === k)).filter((c): c is Claim => c !== undefined);
  const cover: Slide = { key: "cover", title: `${SIDE[pitch.direction]} ${pitch.ticker}`, subtitle: null, section: null, tiles: facts, bars: [], comps: [], rows: [], shown: facts, more: 0 };
  const unwritten = pitch.sections.filter((s) => s.key !== "sizing" && !s.text && s.claim_ids.length === 0);
  const slides = pitch.sections.filter((s) => !unwritten.includes(s)).map((s) => sectionSlide(s, report));
  return { slides: [cover, ...slides], unwritten };
}

/** The sizing, as sentences. The size is the limit checker's, never a model's. */
export function sizingLines(pitch: Pick<Pitch, "sizing">): string[] {
  const s = pitch.sizing;
  if (!s) return ["There is no fund to size against yet. Start one with glint fund init."];
  if (!s.fund_can_act) return [`The fund can't act on this pitch: mandate version ${formatCount(s.mandate_version)} allows no shorts.`];
  return [`Largest size every limit allows: ${formatFrac(s.max_size)} of the fund.`, `Checked against mandate version ${formatCount(s.mandate_version)}. The mandate is checked again when an order is decided.`];
}

/** The newest pitch on the other side of the same report, if one was made. */
export function otherSide(pitches: readonly PitchSummary[], pitch: Pick<Pitch, "report_id" | "direction">): PitchSummary | null {
  return pitches.find((p) => p.report_id === pitch.report_id && p.direction !== pitch.direction) ?? null;
}

/** What a slide holds, for the slide strip. */
export function slideCount(s: Slide): string {
  if (s.key === "cover") return "The call";
  if (s.key === "sizing") return "From the mandate";
  if (s.shown.length === 0) return "No figures";
  return `${formatCount(s.shown.length)} ${s.shown.length === 1 ? "figure" : "figures"}`;
}
