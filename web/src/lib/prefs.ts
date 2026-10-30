// Theme and density are attributes on <html>, persisted per browser in localStorage.

export type Theme = "dark" | "light";
export type Density = "compact" | "comfortable";

export const THEME_KEY = "glint.theme";
export const DENSITY_KEY = "glint.density";

/** Runs in <head> before first paint so the stored theme and density never flash. */
export const PREFS_SCRIPT = `(function(){var d=document.documentElement;try{var t=localStorage.getItem("${THEME_KEY}");if(t!=="dark"&&t!=="light"){t=matchMedia("(prefers-color-scheme: light)").matches?"light":"dark"}d.dataset.theme=t;var n=localStorage.getItem("${DENSITY_KEY}");if(n==="compact"||n==="comfortable")d.dataset.density=n}catch(e){}})();`;

export function applyPref(attr: "theme" | "density", value: string, key: string): void {
  document.documentElement.dataset[attr] = value;
  try {
    localStorage.setItem(key, value);
  } catch {
    // Storage blocked (private mode): the choice lasts for this page only.
  }
}
