// Runs in <head> before first paint, after PREFS_SCRIPT (which sets data-motion from the Settings
// toggle). It tells the stylesheet a script will run the sky, so WT-57's still sky and the moving
// one never both paint: "still" under reduced motion (the toggle or the system setting), else
// "live". With no script the attribute is absent and the still sky is what the page has.

export const SKY_SCRIPT = `(function(){var d=document.documentElement;try{d.dataset.sky=d.dataset.motion==="reduce"||matchMedia("(prefers-reduced-motion: reduce)").matches?"still":"live"}catch(e){d.dataset.sky="live"}})();`;
