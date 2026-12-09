"use client";

import { useRouter } from "next/navigation";
import { useSyncExternalStore } from "react";
import { Menu } from "@/components/ui/Menu";
import { sendCommand } from "@/lib/commands";
import { applyPref, applyReduceMotion, DENSITY_KEY, type Density } from "@/lib/prefs";
import { DEFAULT_THEME, type Theme } from "@/lib/tokens";

function useHtmlAttr<T extends string>(attr: "density" | "theme" | "motion", fallback: T): T {
  return useSyncExternalStore(
    (notify) => {
      const obs = new MutationObserver(notify);
      obs.observe(document.documentElement, { attributes: true, attributeFilter: [`data-${attr}`] });
      return () => obs.disconnect();
    },
    () => (document.documentElement.dataset[attr] as T | undefined) ?? fallback,
    () => fallback,
  );
}

export const useTheme = () => useHtmlAttr<Theme>("theme", DEFAULT_THEME);

/** True while the "Reduce motion" toggle is on. The system setting is separate (ui/motion.ts reads both). */
export const useReduceMotionPref = (): boolean => useHtmlAttr<"reduce" | "system">("motion", "system") === "reduce";

/**
 * "Reduce motion" (docs/design/MOTION.md §12): does what the system setting does, for people who
 * have not set it in the system. On: one settled sky, final states, no animation anywhere. Off:
 * the system setting decides. A switch, named by its visible label.
 */
export function ReduceMotionToggle({ id = "reduce-motion" }: { id?: string }) {
  const on = useReduceMotionPref();
  return (
    <span className="flex items-center gap-3 text-ink-soft">
      <span id={`${id}-label`}>Reduce motion</span>
      <button
        type="button"
        role="switch"
        aria-checked={on}
        aria-labelledby={`${id}-label`}
        onClick={() => applyReduceMotion(!on)}
        className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors duration-150 ease-out ${on ? "border-brand bg-brand" : "border-line-strong bg-well"}`}
      >
        <span aria-hidden className={`inline-block size-4 rounded-full transition-transform duration-150 ease-out ${on ? "translate-x-5.5 bg-on-brand" : "translate-x-1 bg-ink-soft"}`} />
      </button>
    </span>
  );
}

function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-control border border-band-soft/60 p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={`h-6 rounded-control px-2 text-label transition-colors duration-150 ease-out ${
            value === o.value ? "bg-band-ink text-band" : "text-band-soft hover:text-band-ink"
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function DensityToggle() {
  const density = useHtmlAttr<Density>("density", "compact");
  return (
    <Segmented
      label="Density"
      value={density}
      options={[
        { value: "compact", label: "Compact" },
        { value: "comfortable", label: "Comfortable" },
      ]}
      onChange={(v) => applyPref("density", v, DENSITY_KEY)}
    />
  );
}

/** Settings on the top bar: row density, Reduce motion, the keyboard map and the settings page.
 * Reduce motion is the same choice as the switch on the Settings page (MOTION.md §12), one click
 * from any page. The light theme is parked (docs/decisions/WT-41.md): it has no switch, and a
 * stored choice still applies. */
export function SettingsMenu() {
  const density = useHtmlAttr<Density>("density", "compact");
  const reduce = useReduceMotionPref();
  const router = useRouter();
  return (
    <Menu
      label="Settings"
      variant="band"
      items={[
        { id: "compact", label: "Compact rows", checked: density === "compact", onSelect: () => applyPref("density", "compact", DENSITY_KEY) },
        { id: "comfortable", label: "Comfortable rows", checked: density === "comfortable", onSelect: () => applyPref("density", "comfortable", DENSITY_KEY) },
        { id: "reduce-motion", kind: "checkbox", label: "Reduce motion", hint: "A still sky and no animation", checked: reduce, onSelect: () => applyReduceMotion(!reduce) },
        { id: "shortcuts", label: "Keyboard shortcuts", hint: "Press ? anywhere", onSelect: () => sendCommand({ kind: "show-shortcuts" }) },
        { id: "all", label: "All settings", onSelect: () => router.push("/settings") },
      ]}
    />
  );
}
