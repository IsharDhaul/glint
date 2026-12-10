import { describe, expect, it } from "vitest";
import { type AskSources, type Hit, type PitchRef, ask, candidates, destination, presetIn, read } from "./ask";

// A small company table searched the way GET /api/search ranks: exact ticker, ticker prefix, name
// prefix, then anything containing the text. Names are as SEC writes them.
const COMPANIES: [string, string][] = [
  ["ADBE", "ADOBE INC."],
  ["AAPL", "Apple Inc."],
  ["APLE", "Apple Hospitality REIT, Inc."],
  ["AMAT", "APPLIED MATERIALS INC /DE"],
  ["NOW", "ServiceNow, Inc."],
  ["ON", "ON SEMICONDUCTOR CORP"],
  ["IT", "GARTNER INC"],
  ["WELL", "WELLTOWER INC."],
  ["WFC", "WELLS FARGO & COMPANY/MN"],
  ["OTEX", "OPEN TEXT CORP"],
  ["A", "AGILENT TECHNOLOGIES, INC."],
  ["KO", "COCA COLA CO"],
  ["INTC", "INTEL CORP"],
  ["BRK.B", "BERKSHIRE HATHAWAY INC"],
  ["FUND", "Sprott Focus Trust, Inc."],
  ["SYN0042", "Synthetic Co 0042"],
];

function search(q: string): Promise<Hit[]> {
  const t = q.trim().toLowerCase();
  const key = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, "");
  const tiers: Hit[][] = [[], [], [], []];
  for (const [ticker, name] of COMPANIES) {
    if (key(ticker) === key(t)) tiers[0]!.push({ ticker, name, match: "exact" });
    else if (key(ticker).startsWith(key(t))) tiers[1]!.push({ ticker, name, match: "ticker_prefix" });
    else if (name.toLowerCase().replace(/[^a-z0-9 ]/g, "").startsWith(t.replace(/[^a-z0-9 ]/g, ""))) tiers[2]!.push({ ticker, name, match: "name_prefix" });
    else if (name.toLowerCase().includes(t)) tiers[3]!.push({ ticker, name, match: "fuzzy" });
  }
  return Promise.resolve(tiers.flat());
}

const PRESETS = [
  { id: "quality-compounders", name: "Quality compounders" },
  { id: "net-nets", name: "Graham net-nets" },
  { id: "rule-of-40", name: "Rule of 40 (software)" },
  { id: "qarp", name: "Quality at a reasonable price" },
];
const SOURCES: AskSources = { search, presets: PRESETS };
const searched: string[] = [];
const COUNTING: AskSources = { presets: PRESETS, search: (q) => (searched.push(q), search(q)) };

const PITCHES: PitchRef[] = [
  { id: "p-old", ticker: "ADBE", direction: "long", created_at: "2026-11-01T00:00:00Z" },
  { id: "p-new", ticker: "ADBE", direction: "long", created_at: "2026-12-07T22:11:54Z" },
  { id: "p-short", ticker: "INTC", direction: "short", created_at: "2026-12-01T00:00:00Z" },
];

describe("ask: the four examples on Home", () => {
  const cases: [string, Partial<Awaited<ReturnType<typeof ask>>>, string][] = [
    ["Find quality compounders under 20x earnings", { intent: "screen", preset: PRESETS[0], conditions: ["under 20x earnings"] }, "/screener?preset=quality-compounders"],
    ["What protects Adobe's margin?", { intent: "research", ticker: "ADBE", company: "Adobe" }, "/research/ADBE"],
    ["Pitch Adobe long, ten slides", { intent: "pitch", ticker: "ADBE", side: "long" }, "/pitches/p-new"],
    ["Should the fund buy Adobe?", { intent: "debate", ticker: "ADBE", action: "buy" }, "/fund/room?ticker=ADBE&action=buy"],
  ];
  it.each(cases)("%s", async (text, want, href) => {
    const a = await ask(text, SOURCES);
    expect(a).toMatchObject(want);
    expect(destination(a, PITCHES).href).toBe(href);
  });
});

describe("ask: intents", () => {
  const cases: [string, string | null, Record<string, unknown>?][] = [
    // Screens
    ["find companies with ROIC above 15% and debt under 2x", "screen", { conditions: ["above 15%", "under 2x"] }],
    ["screen for graham net-nets", "screen", { preset: PRESETS[1] }],
    ["net nets", "screen", { preset: PRESETS[1] }],
    ["Rule of 40", "screen", { preset: PRESETS[2] }],
    ["qarp please", "screen", { preset: PRESETS[3] }],
    ["stocks under 10x earnings", "screen"],
    ["show me cheap software stocks", "screen"],
    // Research and the filing itself
    ["Why is Intel's margin falling?", "research", { ticker: "INTC" }],
    ["research apple", "research", { ticker: "AAPL", company: "apple" }],
    ["ADBE", "research", { ticker: "ADBE" }],
    ["Read Adobe's annual report", "filing", { ticker: "ADBE" }],
    ["what are the risk factors in the 10-K for Coca Cola", "filing", { ticker: "KO" }],
    // Pitches and sides
    ["Pitch INTC short", "pitch", { ticker: "INTC", side: "short" }],
    ["make slides on Adobe", "pitch", { ticker: "ADBE", side: "long" }],
    ["go short Intel", "pitch", { ticker: "INTC", side: "short" }],
    ["Pitch Berkshire $BRK.B long", "pitch", { ticker: "BRK.B" }],
    // Trades
    ["Should we sell Intel?", "debate", { ticker: "INTC", action: "sell" }],
    ["trim ADBE", "debate", { ticker: "ADBE", action: "trim" }],
    ["debate Apple", "debate", { ticker: "AAPL", action: "buy" }],
    // Nothing to route
    ["hello", null],
    ["", null],
    ["tell me a joke", "research"],
  ];
  it.each(cases)("%s", async (text, intent, want = {}) => {
    const a = await ask(text, SOURCES);
    expect(a.intent).toBe(intent);
    expect(a).toMatchObject(want);
  });
});

describe("ask: tickers that are also words", () => {
  it("a ticker counts only when written in capitals (or after $)", async () => {
    expect(await ask("Should the fund buy NOW?", SOURCES)).toMatchObject({ intent: "debate", ticker: "NOW" });
    expect(await ask("Pitch ON long", SOURCES)).toMatchObject({ intent: "pitch", ticker: "ON", side: "long" });
    expect(await ask("research IT", SOURCES)).toMatchObject({ intent: "research", ticker: "IT" });
    expect(await ask("What does $a make?", SOURCES)).toMatchObject({ ticker: "A" });
  });
  it("the same words in lower case are words", async () => {
    // "now", "on", "it", "well", "open" and "a" are tickers in the build; here they are English.
    const a = await ask("should the fund buy now?", SOURCES);
    expect(a).toMatchObject({ intent: "debate" });
    expect(a.ticker).toBeUndefined();
    expect((await ask("How well is Adobe doing on margins?", SOURCES)).ticker).toBe("ADBE");
    expect(await ask("is it a good time to open a position in apple", SOURCES)).toMatchObject({ intent: "debate", ticker: "AAPL" });
  });
  it("finance abbreviations, quarters and fiscal years are never tickers", () => {
    const texts = candidates("Is ROIC or FCF better than EPS for Q3 FY25 at Adobe? AI and the SEC").map((c) => c.text);
    expect(texts).toEqual(["Adobe"]);
  });
  it("a name matches whole leading words: apple is Apple Inc., well is not Wells Fargo", async () => {
    expect((await ask("research apple", SOURCES)).ticker).toBe("AAPL");
    expect((await ask("research applied", SOURCES)).ticker).toBe("AMAT");
    expect((await ask("research wells", SOURCES)).ticker).toBe("WFC");
    // A capitalised word that is only a prefix of a name is not that company.
    expect((await ask("research Ado", SOURCES)).ticker).toBeUndefined();
  });
  it("a fuzzy hit never counts", async () => {
    // "sprott" is inside "Sprott Focus Trust" but the search answers it as a name prefix; "focus" only fuzzily.
    expect((await ask("research focus", SOURCES)).ticker).toBeUndefined();
  });
  it("mock-mode names with numbers", async () => {
    expect(await ask("Pitch Synthetic Co 0042 short", SOURCES)).toMatchObject({ ticker: "SYN0042", side: "short" });
    expect(await ask("SYN0042", SOURCES)).toMatchObject({ intent: "research", ticker: "SYN0042" });
  });
});

describe("ask: sentences that only look like trades, sides or screens (review, WT-59)", () => {
  it.each([
    // Trade verbs inside a question about the company are research.
    ["How much cash does Apple hold?", "research", { ticker: "AAPL" }],
    ["Why does Apple buy back so many shares?", "research", { ticker: "AAPL" }],
    ["Does Intel own a foundry?", "research", { ticker: "INTC" }],
    ["What would Adobe add to its margin?", "research", { ticker: "ADBE" }],
    ["Find companies that own their factories", "screen", {}],
    // A request to trade is still one.
    ["buy Adobe", "debate", { ticker: "ADBE", action: "buy" }],
    ["Is Adobe a buy?", "debate", { ticker: "ADBE", action: "buy" }],
    ["Let's sell INTC", "debate", { ticker: "INTC", action: "sell" }],
    // "long" and "short" in ordinary phrases are not a side.
    ["How long has Apple paid a dividend?", "research", { ticker: "AAPL" }],
    ["Why did Intel fall short of estimates?", "research", { ticker: "INTC" }],
    ["Does Adobe have a long history of buybacks?", "research", { ticker: "ADBE" }],
    // A side placed like a call is one.
    ["Long Adobe", "pitch", { ticker: "ADBE", side: "long" }],
    ["Adobe short?", "pitch", { ticker: "ADBE", side: "short" }],
    ["go long Intel", "pitch", { ticker: "INTC", side: "long" }],
    ["short INTC", "pitch", { ticker: "INTC", side: "short" }],
    // A capitalised verb or adjective beside the name, and names split by a comma.
    ["Analyze Adobe", "research", { ticker: "ADBE" }],
    ["Summarize Intel's moat", "research", { ticker: "INTC" }],
    ["Is Adobe Cheap?", "research", { ticker: "ADBE" }],
    ["Compare Adobe, Intel", "research", { ticker: "ADBE" }],
    // A named company beats "show me", "find" and a preset's name; many companies stay a screen.
    ["Show me Adobe's margins", "research", { ticker: "ADBE" }],
    ["list Adobe's risks", "research", { ticker: "ADBE" }],
    ["Find Adobe's latest 10-K", "filing", { ticker: "ADBE" }],
    ["Is Apple quality at a reasonable price?", "research", { ticker: "AAPL" }],
    ["Find stocks like INTC", "screen", {}],
    ["Find Quality compounders", "screen", { preset: PRESETS[0] }],
    // A sentence in capitals: its words are words.
    ["SHOULD THE FUND BUY ADBE", "debate", { ticker: "ADBE", action: "buy" }],
    ["SHOULD THE FUND BUY ADOBE", "debate", { ticker: "ADBE", action: "buy" }],
  ] as const)("%s → %s", async (text, intent, extra) => {
    expect(await ask(text, SOURCES)).toMatchObject({ intent, ...extra });
  });

  it("a name tried in parts still stays within the search limit", async () => {
    searched.length = 0;
    expect(await ask("Analyze Adobe", COUNTING)).toMatchObject({ ticker: "ADBE" });
    expect(searched).toEqual(["Analyze Adobe", "Adobe"]);
  });
});

describe("ask: misses are said, not guessed", () => {
  it("a name the build doesn't have stays unresolved, and the bar stays put", async () => {
    const a = await ask("Pitch Zorblax long", SOURCES);
    expect(a).toMatchObject({ intent: "pitch", unresolved: "Zorblax" });
    const d = destination(a, PITCHES);
    expect(d.href).toBeNull();
    expect(d.says).toBe("No company called Zorblax in this build. Try a ticker, or one of these.");
  });
  it("a request that needs a company and names none asks for one", async () => {
    const d = destination(await ask("pitch it long", SOURCES));
    expect(d.href).toBeNull();
    expect(d.says).toContain("Name a company");
  });
  it("screens and unroutable text never search for a company", async () => {
    searched.length = 0;
    await ask("Find quality compounders under 20x earnings", COUNTING);
    await ask("hello", COUNTING);
    expect(searched).toEqual([]);
  });
  it("searches at most four phrases", async () => {
    searched.length = 0;
    await ask("Research Aaa Bbb, CCC, DDD, EEE and FFF", COUNTING);
    expect(searched.length).toBeLessThanOrEqual(4);
  });
});

describe("destination", () => {
  it("a screen without a preset opens the screener and says what isn't applied", async () => {
    const d = destination(await ask("stocks under 10x earnings", SOURCES));
    expect(d).toEqual({ href: "/screener", says: "Opens the screener. Filters in words aren’t built yet, so you add them there.", model: null });
    const p = destination(await ask("Find quality compounders under 20x earnings", SOURCES));
    expect(p.says).toBe("Opens the screener with Quality compounders. “under 20x earnings” isn’t applied: filters in words aren’t built yet.");
  });
  it("a pitch opens the newest stored pitch for that side, or the report that can make one", async () => {
    expect(destination(await ask("Pitch Adobe long", SOURCES), PITCHES).href).toBe("/pitches/p-new");
    const short = destination(await ask("Pitch Adobe short", SOURCES), PITCHES);
    expect(short).toEqual({ href: "/research/ADBE", says: "No short pitch for Adobe yet. Its research report opens, where “Pitch it short” makes one.", model: null });
  });
  it("only pages that can go on to call a model say so", async () => {
    expect(destination(await ask("What protects Adobe's margin?", SOURCES)).model).toBe("report");
    expect(destination(await ask("Should the fund buy Adobe?", SOURCES)).model).toBe("debate");
    expect(destination(await ask("Pitch Adobe long", SOURCES), PITCHES).model).toBeNull();
    expect(destination(await ask("Find quality compounders", SOURCES)).model).toBeNull();
  });
  it("tickers are encoded in links", async () => {
    expect(destination(await ask("research $BRK.B", SOURCES)).href).toBe("/research/BRK.B");
  });
  it("the room without a company opens its index", async () => {
    expect(destination(await ask("start a debate", SOURCES))).toMatchObject({ href: "/fund/room", model: "debate" });
  });
});

describe("read and presetIn are pure", () => {
  it("read needs no search", () => {
    expect(read("Pitch Adobe long, ten slides", PRESETS)).toMatchObject({ intent: "pitch", side: "long", candidates: [{ text: "Adobe", kind: "name" }] });
  });
  it("presetIn prefers the longest name and ignores a parenthesis", () => {
    expect(presetIn("quality at a reasonable price", PRESETS)?.id).toBe("qarp");
    expect(presetIn("rule of 40", PRESETS)?.id).toBe("rule-of-40");
    expect(presetIn("quality", PRESETS)).toBeUndefined();
  });
});
