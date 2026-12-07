// The screener keeps its state in the URL with history.pushState/replaceState (?s=, ?t=, ?d=, ?c=).
// Next's router treats such a write as a navigation of its own. If one lands just after a link to
// another page was clicked, while the router is still loading that page, the router follows the
// write and drops the link: "Full page" did nothing when clicked the instant the drawer opened or
// a preset settled. The page being left doesn't need its URL kept up to date, so once a way out
// is taken, every URL writer on the screener stops.

let leaving = false;
let installed = false;

function install(): void {
  if (installed || typeof document === "undefined") return;
  installed = true;
  // Capture phase: before Next's Link handles the click and starts the navigation.
  document.addEventListener(
    "click",
    (e) => {
      if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (!a || a.target === "_blank" || a.origin !== window.location.origin) return;
      if (a.pathname === window.location.pathname) return;
      leaving = true;
      // If the navigation never happens (the next page failed to load), start writing again.
      const from = window.location.pathname;
      window.setTimeout(() => {
        if (window.location.pathname === from) leaving = false;
      }, 5000);
    },
    true,
  );
  // Back/Forward, or the next page's own writes: a new page starts clean.
  window.addEventListener("popstate", () => (leaving = false));
}

/** True once a link to another page has been clicked, until that page mounts, Back is used, or the navigation times out. */
export function isLeaving(): boolean {
  install();
  return leaving;
}

/** Call when a page that writes URL state mounts, so the click listener is in place early. */
export function watchLeaving(): void {
  install();
  leaving = false;
}
