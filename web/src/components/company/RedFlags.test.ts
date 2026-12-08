import { describe, expect, it } from "vitest";
import { loadPresetFiles } from "@/mocks/presetFiles";
import { isRedFlagPreset } from "./RedFlags";

describe("red-flag presets", () => {
  it("`kind` picks exactly the risk screens in config/presets", async () => {
    const presets = await loadPresetFiles();
    expect(presets.filter(isRedFlagPreset).map((p) => p.id).sort()).toEqual(["accruals-risk", "dilution-watch"]);
  });
});
