"use client";

import { useSyncExternalStore } from "react";
import { applyPref, DENSITY_KEY, THEME_KEY, type Density, type Theme } from "@/lib/prefs";

function useHtmlAttr<T extends string>(attr: "theme" | "density", fallback: T): T {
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
    <div role="radiogroup" aria-label={label} className="inline-flex rounded border border-line-strong bg-surface p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={`h-6 rounded-sm px-2 text-xs transition-colors duration-150 ease-out ${
            value === o.value ? "bg-surface-2 text-text" : "text-muted hover:text-text"
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function ThemeToggle() {
  const theme = useHtmlAttr<Theme>("theme", "dark");
  return (
    <Segmented
      label="Theme"
      value={theme}
      options={[
        { value: "dark", label: "Dark" },
        { value: "light", label: "Light" },
      ]}
      onChange={(v) => applyPref("theme", v, THEME_KEY)}
    />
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
