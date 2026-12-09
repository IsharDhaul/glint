// Display preferences are attributes on <html>, persisted per browser in localStorage: density,
// theme and reduced motion (data-motion="reduce", docs/design/MOTION.md §12). Night is the default theme, Assay the other (PLAN.md D11; `Theme` in
// contracts/enums.py). The settings API (WT-12's /api/me/settings) can take over storage later.

import { THEMES, type Theme } from "@/lib/tokens";

export type Density = "compact" | "comfortable";

export const DENSITY_KEY = "glint.density";
export const THEME_KEY = "glint.theme";
/** "reduce" while the Settings toggle is on; absent otherwise, and the system setting decides. */
export const MOTION_KEY = "glint.motion";

/** Runs in <head> before first paint so no stored preference flashes. */
export const PREFS_SCRIPT = `(function(){var d=document.documentElement;try{var n=localStorage.getItem("${DENSITY_KEY}");if(n==="compact"||n==="comfortable")d.dataset.density=n;var t=localStorage.getItem("${THEME_KEY}");if(${JSON.stringify(THEMES)}.indexOf(t)>=0)d.dataset.theme=t;if(localStorage.getItem("${MOTION_KEY}")==="reduce")d.dataset.motion="reduce"}catch(e){}})();`;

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

/** The "Reduce motion" toggle (MOTION.md §12): on stores the choice; off returns to the system setting. */
export function applyReduceMotion(reduce: boolean): void {
  if (reduce) document.documentElement.dataset.motion = "reduce";
  else delete document.documentElement.dataset.motion;
  try {
    if (reduce) localStorage.setItem(MOTION_KEY, "reduce");
    else localStorage.removeItem(MOTION_KEY);
  } catch {
    // Storage blocked (private mode): the choice lasts for this page only.
  }
}
