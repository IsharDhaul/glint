"use client";

import { useSyncExternalStore } from "react";
import { Menu } from "@/components/ui/Menu";
import { sendCommand } from "@/lib/commands";
import { applyPref, applyTheme, DENSITY_KEY, type Density } from "@/lib/prefs";
import { DEFAULT_THEME, THEME_LABEL, THEMES, type Theme } from "@/lib/tokens";

function useHtmlAttr<T extends string>(attr: "density" | "theme", fallback: T): T {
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

/** Night or Assay, on the band (wide screens); phones switch it in the Settings menu. */
export function ThemeToggle() {
  const theme = useTheme();
  return <Segmented label="Theme" value={theme} options={THEMES.map((t) => ({ value: t, label: THEME_LABEL[t] }))} onChange={applyTheme} />;
}

/** Settings on the header band: theme, row density and the keyboard map. */
export function SettingsMenu() {
  const density = useHtmlAttr<Density>("density", "compact");
  const theme = useTheme();
  return (
    <Menu
      label="Settings"
      variant="band"
      items={[
        ...THEMES.map((t) => ({ id: t, label: `${THEME_LABEL[t]} theme`, checked: theme === t, onSelect: () => applyTheme(t) })),
        { id: "compact", label: "Compact rows", checked: density === "compact", onSelect: () => applyPref("density", "compact", DENSITY_KEY) },
        { id: "comfortable", label: "Comfortable rows", checked: density === "comfortable", onSelect: () => applyPref("density", "comfortable", DENSITY_KEY) },
        { id: "shortcuts", label: "Keyboard shortcuts", hint: "Press ? anywhere", onSelect: () => sendCommand({ kind: "show-shortcuts" }) },
      ]}
    />
  );
}
