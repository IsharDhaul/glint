// Display preferences are attributes on <html>, persisted per browser in localStorage: density
// and theme. Night is the default theme, Assay the other (PLAN.md D11; `Theme` in
// contracts/enums.py). The settings API (WT-12's /api/me/settings) can take over storage later.

import { THEMES, type Theme } from "@/lib/tokens";

export type Density = "compact" | "comfortable";

export const DENSITY_KEY = "glint.density";
export const THEME_KEY = "glint.theme";

/** Runs in <head> before first paint so neither stored preference flashes. */
export const PREFS_SCRIPT = `(function(){var d=document.documentElement;try{var n=localStorage.getItem("${DENSITY_KEY}");if(n==="compact"||n==="comfortable")d.dataset.density=n;var t=localStorage.getItem("${THEME_KEY}");if(${JSON.stringify(THEMES)}.indexOf(t)>=0)d.dataset.theme=t}catch(e){}})();`;

export function applyPref(attr: "density" | "theme", value: string, key: string): void {
  document.documentElement.dataset[attr] = value;
  try {
    localStorage.setItem(key, value);
  } catch {
    // Storage blocked (private mode): the choice lasts for this page only.
  }
}

export function applyTheme(theme: Theme): void {
  applyPref("theme", theme, THEME_KEY);
}
