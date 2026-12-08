// Mock scenarios let the UI states (SPEC §3.3) be exercised on purpose:
//   ?mock=down     every API call fails at the network level ("API down")
//   ?mock=nobuild  every call returns 503 NO_BUILD ("run glint refresh first")
//   ?mock=empty    screens return zero results
//   ?mock=slow     every call waits 1.5 s (loading states)
//   ?mock=fresh    a first run: no fund yet, until "Start the paper fund" (then the mock fund)
//   ?mock=ok       back to normal
// The choice sticks for the tab (sessionStorage) so client navigation keeps it.

export const SCENARIOS = ["ok", "down", "nobuild", "empty", "slow", "fresh"] as const;
export type Scenario = (typeof SCENARIOS)[number];

const KEY = "glint.mockScenario";
const FRESH_FUND_KEY = "glint.mockFreshFundStarted";

export function readScenario(): Scenario {
  if (typeof window === "undefined") return "ok";
  try {
    const fromUrl = new URLSearchParams(window.location.search).get("mock");
    if (fromUrl && (SCENARIOS as readonly string[]).includes(fromUrl)) {
      // Switching scenario by URL ends a first run: ?mock=fresh after another one starts over.
      if (sessionStorage.getItem(KEY) !== fromUrl) sessionStorage.removeItem(FRESH_FUND_KEY);
      sessionStorage.setItem(KEY, fromUrl);
      return fromUrl as Scenario;
    }
    const stored = sessionStorage.getItem(KEY);
    if (stored && (SCENARIOS as readonly string[]).includes(stored)) return stored as Scenario;
  } catch {
    // Storage blocked: URL only.
  }
  return "ok";
}

// ?mock=fresh: whether this tab has started its fund (POST /api/fund/init). Once started, the
// fund routes serve the engine's illustrative fund, as in every other scenario: mock mode has no
// engine to open a new one, and a hand-made "new fund" would be invented data.

export function freshFundStarted(): boolean {
  try {
    return sessionStorage.getItem(FRESH_FUND_KEY) === "1";
  } catch {
    return false;
  }
}

export function startFreshFund(): void {
  try {
    sessionStorage.setItem(FRESH_FUND_KEY, "1");
  } catch {
    // Storage blocked: the fund appears for this page only.
  }
}

/** The first-run scenario, before its fund is started: the fund routes answer as with no fund. */
export const noFundYet = (): boolean => readScenario() === "fresh" && !freshFundStarted();
