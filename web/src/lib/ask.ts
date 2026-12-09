// Ask Nebula (WT-59): the prompt bar on Home routes a request to the page that does the work. It
// does not chat, and nothing here calls a model. Version 1 is rules: a sentence in, what it reads
// like and the company it names out. A model-based router can sit behind the same `ask()` later.
//
// Three parts, so each is easy to test:
//   read()        pure: the rules. Intent, side, action, preset, and the phrases that may name a company.
//   ask()         async: read(), then each company phrase through the existing company search.
//   destination() pure: where the answer goes, and the sentence the bar shows before sending.
//
// The routing rules and their known misses are in docs/decisions/WT-59.md.

export type Intent = "screen" | "research" | "filing" | "pitch" | "debate";
export type Side = "long" | "short";
export type Action = "buy" | "add" | "trim" | "sell";

/** The part of a search hit the router reads (GET /api/search, components["schemas"]["SearchHit"]). */
export interface Hit {
  ticker: string;
  name: string;
  match: "exact" | "ticker_prefix" | "name_prefix" | "fuzzy";
}

export interface PresetRef {
  id: string;
  name: string;
}

/** A phrase that may name a company, and how it was written. */
export interface Candidate {
  text: string;
  /** `ticker`: written in capitals or after `$`; `name`: capitalised words; `word`: lower case, the last resort. */
  kind: "ticker" | "name" | "word";
}

export interface Reading {
  intent: Intent | null;
  side?: Side;
  action?: Action;
  preset?: PresetRef;
  /** Conditions in the sentence ("under 20x earnings"), which the bar cannot apply yet. */
  conditions: string[];
  candidates: Candidate[];
}

export interface Asked {
  /** What the request reads like; null when no rule matches. */
  intent: Intent | null;
  ticker?: string;
  /** How the company was named in the sentence (or the ticker), for the line under the bar. */
  company?: string;
  side?: Side;
  action?: Action;
  preset?: PresetRef;
  conditions: string[];
  /** A phrase that looked like a company but matched none in the build. */
  unresolved?: string;
  text: string;
}

export interface AskSources {
  /** The existing company search, in the API's order. */
  search(q: string): Promise<readonly Hit[]>;
  presets: readonly PresetRef[];
}

// ---------------------------------------------------------------------------------------- rules

const has = (re: RegExp, s: string) => re.test(s);

const DEBATE_ASK = /\b(should (the|my|our|this) fund|should we (buy|sell|trim|add|own|hold)|debate|argue|agent room)\b/;
const PITCH_ASK = /\b(pitch(es|ing)?|slides?|deck|powerpoint)\b/;
const TRADE_VERB = /\b(buy|sell|trim|add to|own|hold|position in)\b/;
// "long" and "short" as a side, not "long-term", "short list" or "in the long run".
const SIDE_WORD = /\b(long|short)\b(?![-\s]?(term|list|run|ago|time|while|way|story|interest))/;
const SCREEN_ASK = /\b(find|screen|screener|filter|list|show me|search for|which (companies|stocks)|stocks? (with|that|under|over|trading)|companies (with|that|under|over|trading))\b/;
// A condition: a comparison with a figure, "under 20x earnings", "ROIC above 15%", "at least 10%".
const CONDITION = /\b(under|below|over|above|at least|at most|more than|less than|greater than|between)\s+\$?\d[\d.,]*\s*(x|%|times|percent|[kmb]n?\b|billion|million)?(\s+(earnings|sales|revenue|fcf|free cash flow|ebitda|book|growth|margin|yield))?/g;
const FILING_ASK = /\b(10-?k|10-?q|annual report|quarterly report|risk factors?|the filing|its filing)\b/;
const RESEARCH_ASK = /\b(research|report|what|why|how|who|when|explain|tell me|look at|analy[sz]e|margin|moat|risk|valuation|cheap|expensive|worth|growth|compet\w*)\b/;

/** Capitalised words that are part of the question, not a company. */
const SENTENCE_WORDS = new Set(
  (
    "a an and are as at be but by can could did do does find for from give has have how i if in into is it its let list make me my no not of on or our pitch please read research screen " +
    "should show tell than that the their them then there these they this to us was we what when where which who why will with would you your write build argue debate open " +
    "buy sell trim add own hold long short go going compare explain look run is are was were"
  ).split(" "),
);

/** Lower-case words that never name a company, so the last-resort search skips them. */
const VOCAB = new Set([
  ...SENTENCE_WORDS,
  ..."about after again better worse bigger smaller faster slower stronger weaker position positions hello hi hey thanks thank joke against all also am any around back because been before being best between both business buyback buybacks case cash cheap cheaper company companies cost costs current dark day days debt deck down during each earnings ebitda enough even ever every expensive few first fund funds good great growth half high higher holding idea into just keep kind last less like likely little low lower lot many margin margins market markets may more most much must near need new next now off old once one only other out over own price prices pricing protect protects quality quarter quarterly real really return returns revenue risk risks right same sector see share shares since slide slides small so some stock stocks such sure take than thing things think three time today too top two under up value very want way ways well while worth year years yet ten five four six seven eight nine twelve percent times earnings sales book yield valuation moat competition compete competitors annual filing filings report reports question questions money".split(
    " ",
  ),
]);

/** Capitalised abbreviations that are finance words, not tickers. */
const NOT_TICKERS = new Set(
  "AI API CAGR CEO CFO COO CTO DCF EBIT EBITDA EPS ESG ETF EU EV FCF FX GAAP GDP IFRS IPO IRR NAV OK PE PEG ROA ROE ROIC SBC SEC SPAC TTM UK US USA USD YOY QOQ MRQ LTM ARR NRR".split(
    " ",
  ),
);

const TICKER_SHAPE = /^[A-Z][A-Z0-9]{1,6}(?:[.-][A-Z])?$/;
const QUARTER_OR_YEAR = /^(Q[1-4]|FY\d{2,4}|H[12])$/;

/** Words of the sentence with their offsets, punctuation kept apart. */
function words(text: string): { w: string; start: number }[] {
  const out: { w: string; start: number }[] = [];
  for (const m of text.matchAll(/\$?[A-Za-z0-9][A-Za-z0-9&'’.-]*/g)) {
    // Trailing full stops and apostrophes are punctuation ("Adobe." "Adobe's").
    const w = m[0].replace(/['’]s$/i, "").replace(/[.'’-]+$/, "");
    if (w) out.push({ w, start: m.index });
  }
  return out;
}

/** The phrases that may name a company, best first: tickers, then capitalised names, then plain words. */
export function candidates(text: string): Candidate[] {
  const ws = words(text);
  const tickers: Candidate[] = [];
  const names: Candidate[] = [];
  const plain: Candidate[] = [];
  let run: string[] = [];
  const flush = () => {
    if (run.length) names.push({ text: run.join(" "), kind: "name" });
    run = [];
  };
  ws.forEach(({ w }, i) => {
    const lower = w.toLowerCase();
    if (w.startsWith("$") && w.length > 1) {
      flush();
      tickers.push({ text: w.slice(1).toUpperCase(), kind: "ticker" });
      return;
    }
    const caps = TICKER_SHAPE.test(w) && w === w.toUpperCase() && /[A-Z]/.test(w);
    if (caps && !NOT_TICKERS.has(w) && !QUARTER_OR_YEAR.test(w)) {
      flush();
      tickers.push({ text: w, kind: "ticker" });
      return;
    }
    const capitalised = /^[A-Z][a-z]/.test(w) || (/^[A-Z]/.test(w) && w.includes("-"));
    // The first word of a sentence is capitalised anyway: only a word that isn't part of the question counts.
    if (capitalised && !(i === 0 && SENTENCE_WORDS.has(lower)) && !SENTENCE_WORDS.has(lower)) {
      run.push(w);
      return;
    }
    // A number right after a name belongs to it ("Synthetic Co 0042").
    if (run.length && /^\d+$/.test(w)) {
      run.push(w);
      return;
    }
    flush();
    if (/^[a-z][a-z-]{2,}$/.test(w) && !VOCAB.has(lower) && !caps) plain.push({ text: w, kind: "word" });
  });
  flush();
  const seen = new Set<string>();
  return [...tickers, ...names, ...plain].filter((c) => {
    const k = c.text.toLowerCase();
    if (seen.has(k)) return false;
    seen.add(k);
    return true;
  });
}

const norm = (s: string) =>
  ` ${s
    .toLowerCase()
    .replace(/\([^)]*\)/g, " ")
    .replace(/[^a-z0-9]+/g, " ")
    .trim()} `;

/** The preset a sentence names, by its name or its id, as whole words. */
export function presetIn(text: string, presets: readonly PresetRef[]): PresetRef | undefined {
  const t = norm(text);
  let best: { p: PresetRef; len: number } | undefined;
  for (const p of presets) {
    for (const form of [p.name, p.id]) {
      const f = norm(form);
      if (f.trim().length < 3) continue;
      if (t.includes(f) && (!best || f.length > best.len)) best = { p, len: f.length };
    }
  }
  return best?.p;
}

/** The rules. Pure: the sentence and the preset list in, what it reads like out. */
export function read(text: string, presets: readonly PresetRef[] = []): Reading {
  const s = text.toLowerCase().replace(/\s+/g, " ").trim();
  const preset = presetIn(s, presets);
  const conditions = [...s.matchAll(CONDITION)].map((m) => m[0].trim());
  const sideMatch = SIDE_WORD.exec(s);
  const side: Side | undefined = sideMatch ? (sideMatch[1] as Side) : undefined;
  const actionMatch = /\b(buy|sell|trim|add)\b/.exec(s);
  const action = (actionMatch?.[1] as Action | undefined) ?? undefined;
  const cands = candidates(text);
  const base = { conditions, candidates: cands } as const;

  if (!s) return { intent: null, ...base };
  if (has(DEBATE_ASK, s) && !has(PITCH_ASK, s)) return { intent: "debate", action: action ?? "buy", ...base };
  if (has(PITCH_ASK, s)) return { intent: "pitch", side: side ?? "long", ...base };
  if (has(TRADE_VERB, s)) return { intent: "debate", action: action ?? "buy", ...base };
  if (side && cands.length) return { intent: "pitch", side, ...base };
  if (preset || has(SCREEN_ASK, s) || conditions.length) return { intent: "screen", ...(preset ? { preset } : {}), ...base };
  if (has(FILING_ASK, s)) return { intent: "filing", ...base };
  // A name or a ticker reads as research on its own; a plain lower-case word only beside a question.
  if (cands.some((c) => c.kind !== "word") || has(RESEARCH_ASK, s)) return { intent: "research", ...base };
  return { intent: null, ...base };
}

// ---------------------------------------------------------------------------------- resolution

const NEEDS_COMPANY: readonly Intent[] = ["research", "filing", "pitch", "debate"];

/** Does a search hit answer this phrase? Exact tickers for tickers; whole leading words of the name otherwise. */
export function accepts(c: Candidate, hit: Hit): boolean {
  if (c.kind === "ticker") return hit.match === "exact";
  // "apple" is Apple Inc., not Applied Materials; "well" is not Wells Fargo.
  const name = norm(hit.name);
  const phrase = norm(c.text);
  if (c.kind === "name" && hit.match === "exact") return true;
  return (hit.match === "name_prefix" || hit.match === "exact") && name.startsWith(phrase);
}

/**
 * Ask: read the sentence, then find the company it names through the company search. The same
 * signature can later be answered by a model; callers never see the difference.
 */
export async function ask(text: string, sources: AskSources): Promise<Asked> {
  const r = read(text, sources.presets);
  const out: Asked = { intent: r.intent, conditions: r.conditions, text };
  if (r.side) out.side = r.side;
  if (r.action) out.action = r.action;
  if (r.preset) out.preset = r.preset;
  if (!r.intent || !NEEDS_COMPANY.includes(r.intent)) return out;
  // Plain lower-case words are tried only when nothing was written like a name or a ticker.
  const strong = r.candidates.filter((c) => c.kind !== "word");
  const tries = (strong.length ? strong : r.candidates).slice(0, 4);
  for (const c of tries) {
    const hits = await sources.search(c.text);
    const hit = hits.find((h) => accepts(c, h));
    if (hit) {
      out.ticker = hit.ticker;
      out.company = c.kind === "ticker" ? hit.ticker : c.text;
      return out;
    }
  }
  // A name or a ticker that matched nothing is worth saying; a stray lower-case word is not.
  const missed = strong[0];
  if (missed) out.unresolved = missed.text;
  return out;
}

// --------------------------------------------------------------------------------- destination

/** The stored pitches the router can open (GET /api/pitches). */
export interface PitchRef {
  id: string;
  ticker: string;
  direction: Side;
  created_at: string;
}

export interface Destination {
  /** Where the bar goes; null when it stays and shows the examples. */
  href: string | null;
  /** What happens on send, in one sentence, said before sending. */
  says: string;
  /** Whether the page it opens can go on to call a model (so the bar shows what that costs). */
  model: "report" | "debate" | null;
}

const enc = encodeURIComponent;
const possessive = (name: string) => (/s$/i.test(name) ? `${name}’` : `${name}’s`);

/** Where an answer goes. Pure: the answer and the stored pitches in, a link and a sentence out. */
export function destination(a: Asked, pitches: readonly PitchRef[] = []): Destination {
  const who = a.company ?? a.ticker ?? "";
  const missing = (example: string): Destination => ({
    href: null,
    says: a.unresolved ? `No company called ${a.unresolved} in this build. Try a ticker, or one of these.` : `Name a company, as in “${example}”.`,
    model: null,
  });
  switch (a.intent) {
    case "screen": {
      const unapplied = a.conditions.length ? ` “${a.conditions.join("”, “")}” isn’t applied: filters in words aren’t built yet.` : "";
      if (a.preset) return { href: `/screener?preset=${enc(a.preset.id)}`, says: `Opens the screener with ${a.preset.name}.${unapplied}`, model: null };
      return { href: "/screener", says: `Opens the screener. Filters in words aren’t built yet, so you add them there.`, model: null };
    }
    case "research":
      if (!a.ticker) return missing("What protects Adobe’s margin?");
      return { href: `/research/${enc(a.ticker)}`, says: `Opens ${possessive(who)} research report.`, model: "report" };
    case "filing":
      if (!a.ticker) return missing("Read Adobe’s annual report");
      return { href: `/research/${enc(a.ticker)}/filing`, says: `Opens ${possessive(who)} annual report, in the filing’s own words.`, model: null };
    case "pitch": {
      if (!a.ticker) return missing("Pitch Adobe long, ten slides");
      const side = a.side ?? "long";
      const stored = pitches
        .filter((p) => p.ticker.toUpperCase() === a.ticker!.toUpperCase() && p.direction === side)
        .sort((x, y) => y.created_at.localeCompare(x.created_at))[0];
      if (stored) return { href: `/pitches/${enc(stored.id)}`, says: `Opens the ${side} pitch for ${who}.`, model: null };
      return {
        href: `/research/${enc(a.ticker)}`,
        says: `No ${side} pitch for ${who} yet. Its research report opens, where “Pitch it ${side}” makes one.`,
        model: null,
      };
    }
    case "debate": {
      const action = a.action ?? "buy";
      if (!a.ticker) {
        if (a.unresolved) return missing("Should the fund buy Adobe?");
        return { href: "/fund/room", says: "Opens the agent room. Nothing starts until you start it.", model: "debate" };
      }
      return {
        href: `/fund/room?ticker=${enc(a.ticker)}&action=${action}`,
        says: `Opens the agent room with ${who} to ${action}. Nothing starts until you start it.`,
        model: "debate",
      };
    }
    default:
      return { href: null, says: "That doesn’t read like a screen, a report, a pitch or a trade. Try one of these.", model: null };
  }
}
