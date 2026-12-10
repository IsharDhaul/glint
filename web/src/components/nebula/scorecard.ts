// The scorecard's pure part (WT-69, NEBULA.md N1): ordering the books, naming the notices in
// words, formatting each figure by the unit the engine gives it, and laying the books' values out
// as lines. Nothing here computes a figure: every number shown is one the engine returned
// (`GET /api/fund/scorecard`), formatted.

import type { components } from "@/lib/api/types";
import { formatCount, formatFrac, formatPp, formatScore, formatUsd } from "@/lib/format";

type S = components["schemas"];
export type Scorecard = S["Scorecard"];
export type Book = S["ScorecardBook"];
export type ScoreValue = S["ScoreValue"];
export type Notice = S["ScorecardNotice"];
export type NoticeCode = S["ScorecardNoticeCode"];
export type BookId = S["ScorecardBookId"];

/** The fund first, then its benchmark, then the two shadow books. */
export const BOOK_ORDER: readonly BookId[] = ["fund", "spy", "equal_weight_screen", "screen_rules"];

export function orderedBooks(books: readonly Book[]): Book[] {
  const rank = (id: BookId) => {
    const i = BOOK_ORDER.indexOf(id);
    return i < 0 ? BOOK_ORDER.length : i;
  };
  return [...books].sort((a, b) => rank(a.id) - rank(b.id));
}

/** Each notice's title in words; the engine's sentence follows it, unchanged. */
export const NOTICE_TITLE: Record<NoticeCode, string> = {
  shadow_books: "Shadow books, not a backtest",
  too_early: "Too early to tell",
  no_risk_ratios: "No risk ratios yet",
  no_screen_run: "Sessions with no screen run",
  carried_forward: "Screen runs carried forward",
  no_ranks: "Runs stored without their rank order",
  conviction_not_probability: "Conviction is not a probability",
};

/**
 * The engine's sentence under a heading that already says its opening words: "Too early to tell:
 * 5 matured…" under "Too early to tell" reads "5 matured…". Otherwise the sentence as sent.
 */
export function afterTitle(message: string, title: string): string {
  const lead = `${title.toLowerCase()}:`;
  if (!message.toLowerCase().startsWith(lead)) return message;
  const rest = message.slice(lead.length).trim();
  return rest ? rest[0]!.toUpperCase() + rest.slice(1) : message;
}

/** A notice code in words; a code this page doesn't know yet shows as itself. */
export const noticeTitle = (code: string): string => {
  const t = NOTICE_TITLE[code as NoticeCode];
  if (t) return t;
  const words = code.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
};

export type Notices = {
  /** "Too early to tell", while the scorecard says so. */
  tooEarly: Notice | null;
  /** Shadow books, not a backtest: the chart's caption. */
  shadow: Notice | null;
  /** Conviction is not a probability: shown with the calibration. */
  conviction: Notice | null;
  /** Notices about one book, in book order. */
  books: Notice[];
  /** Anything else, in the engine's order. */
  other: Notice[];
};

/** The scorecard's own notices, sorted to where each is shown. None is dropped. */
export function sortNotices(notices: readonly Notice[]): Notices {
  const out: Notices = { tooEarly: null, shadow: null, conviction: null, books: [], other: [] };
  for (const n of notices) {
    if (n.book) out.books.push(n);
    else if (n.code === "too_early" && !out.tooEarly) out.tooEarly = n;
    else if (n.code === "shadow_books" && !out.shadow) out.shadow = n;
    else if (n.code === "conviction_not_probability" && !out.conviction) out.conviction = n;
    else out.other.push(n);
  }
  // A notice about a book the page doesn't know sorts after the known ones.
  const rank = (n: Notice) => {
    const i = BOOK_ORDER.indexOf(n.book!);
    return i < 0 ? BOOK_ORDER.length : i;
  };
  out.books.sort((a, b) => rank(a) - rank(b));
  return out;
}

/** A figure in its unit: 0.0899 frac → "9.0%", 1.077 x → "1.08", 111.67 sessions → "111.67 sessions". Null stays null. */
export function scoreText(v: ScoreValue, opts: { gap?: boolean } = {}): string | null {
  if (v.value === null || v.value === undefined) return null;
  const x = v.value;
  switch (v.unit) {
    case "frac":
      return opts.gap ? formatPp(x) : formatFrac(x);
    case "usd":
      return formatUsd(x);
    case "sessions":
      return `${formatScore(x)} ${x === 1 ? "session" : "sessions"}`;
    case "count":
      return formatCount(x);
    case "x":
      return formatScore(x);
  }
}

/** The process counts' keys in words, in the order a debate can end. */
const DEBATE_WORD: Record<string, string> = {
  approved: "approved",
  resized: "approved at a smaller size",
  rejected: "rejected",
  no_action: "ended with no action",
  blocked: "blocked by the mandate",
  withheld: "withheld",
  awaiting_decision: "waiting for you",
  running: "in progress",
};

/** Debates by outcome as the engine counted them, zeros left out: [[4, "approved"], ...]. */
export function debateCounts(debates: Record<string, number>): { n: number; word: string; key: string }[] {
  const keys = Object.keys(DEBATE_WORD);
  return Object.entries(debates)
    .filter(([, n]) => n > 0)
    .sort(([a], [b]) => {
      const ia = keys.indexOf(a);
      const ib = keys.indexOf(b);
      return (ia < 0 ? keys.length : ia) - (ib < 0 ? keys.length : ib);
    })
    .map(([key, n]) => ({ key, n, word: DEBATE_WORD[key] ?? key.replaceAll("_", " ") }));
}

// ---------------------------------------------------------------------------------------------
// The chart: each book's value, in dollars, as the engine gives it. Every book starts at the
// fund's capital on the fund's first session, so the lines share one scale with no rebasing.

export type Line = { id: BookId; label: string; d: string; last: { session: string; value: number } | null };
export type Chart = { lines: Line[]; min: number; max: number; first: string | null; last: string | null };

/**
 * Lines in a `width` × `height` box: x is the session's place among every session any book has,
 * y the value between the lowest and highest value of any book (with the box's edges as margin).
 */
export function chartLines(books: readonly Book[], width: number, height: number, pad = 6): Chart {
  const sessions = [...new Set(books.flatMap((b) => b.points.map((p) => p.session)))].sort();
  const at = new Map(sessions.map((s, i) => [s, i]));
  const values = books.flatMap((b) => b.points.map((p) => p.value));
  if (sessions.length === 0 || values.length === 0) return { lines: [], min: 0, max: 0, first: null, last: null };
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const xOf = (s: string) => (sessions.length === 1 ? width / 2 : ((at.get(s) ?? 0) / (sessions.length - 1)) * width);
  const yOf = (v: number) => pad + (1 - (v - min) / span) * (height - 2 * pad);
  // SVG coordinates, not figures on the page: two decimals are plenty.
  const at2 = (v: number) => Math.round(v * 100) / 100;
  const lines = orderedBooks(books).map((b) => {
    const pts = [...b.points].sort((p, q) => p.session.localeCompare(q.session));
    const d = pts.map((p, i) => `${i === 0 ? "M" : "L"}${at2(xOf(p.session))} ${at2(yOf(p.value))}`).join(" ");
    const end = pts.at(-1);
    return { id: b.id, label: b.label, d, last: end ? { session: end.session, value: end.value } : null };
  });
  return { lines, min, max, first: sessions[0]!, last: sessions.at(-1)! };
}
