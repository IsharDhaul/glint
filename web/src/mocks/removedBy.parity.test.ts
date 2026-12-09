// The mock's universe exclusions by rule (mocks/removedBy.ts) against the Python engine's
// FunnelStep.removed_by, for every case in web/mocks/parity.json (`glint fixtures synthetic`).

import { describe, expect, it } from "vitest";
import parity from "../../mocks/parity.json";
import type { Screen } from "@/lib/screen/types";
import { MOCK_DATA } from "./data";
import { mockScreen } from "./generate";

describe.each(parity.cases.map((c) => [c.screen.name, c] as const))("removed_by parity: %s", (_name, c) => {
  it("same counts per universe rule, in the same order; null on filter steps", () => {
    const got = mockScreen(MOCK_DATA, c.screen as unknown as Screen).funnel;
    const want = c.funnel as { removed_by?: Record<string, number> | null }[];
    expect(Object.entries(got[0]!.removed_by ?? {})).toEqual(Object.entries(want[0]!.removed_by ?? {}));
    for (const step of got.slice(1)) expect(step.removed_by ?? null).toBeNull();
  });
});
