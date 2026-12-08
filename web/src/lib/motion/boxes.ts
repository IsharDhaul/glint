// Cached boxes (docs/design/MOTION.md §10): "Boxes come from ResizeObserver and
// IntersectionObserver, cached. The loop never reads layout."
//
// An element's box is measured when an observer says something changed (its own size, the page's
// height, its entry to or exit from the viewport, a window resize, fonts arriving) and kept in page
// coordinates. A frame turns it into viewport coordinates by subtracting the scroll position it
// already has. Nothing here runs inside a frame.

/** A rectangle in page coordinates (CSS px from the document's top-left corner). */
export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** A watched element: its last measured box (mutated in place), and whether it is near the viewport. */
export interface Watched {
  readonly el: Element;
  readonly box: Box;
  /** False until the first measurement, and while the element has no box (display: none). */
  has: boolean;
  /** Within the viewport, give or take a fifth of its height. */
  seen: boolean;
}

/** The page: the viewport's size and the document's scrollable height. */
export interface PageSize {
  w: number;
  h: number;
  scrollH: number;
}

export interface BoxWatcher {
  /** Start watching; returns the record the frame may read, and the way to stop. */
  watch(el: Element, onChange?: () => void): { record: Watched; stop: () => void };
  /** Measure every watched element again (a route change, a font swap). */
  measureAll(): void;
  /** The page's size, kept current. The same object for the watcher's life. */
  readonly page: PageSize;
  /** Called after the page's size or any box changed. */
  subscribe(cb: () => void): () => void;
  destroy(): void;
}

/** A client rect at a scroll position, as a page box. Pure. */
export function toPageBox(rect: { left: number; top: number; width: number; height: number }, scrollX: number, scrollY: number, out: Box): Box {
  out.x = rect.left + scrollX;
  out.y = rect.top + scrollY;
  out.w = rect.width;
  out.h = rect.height;
  return out;
}

/** A page box in viewport coordinates at a scroll position. Pure; the frame's only box maths. */
export function toViewBox(box: Box, scrollY: number, out: Box): Box {
  out.x = box.x;
  out.y = box.y - scrollY;
  out.w = box.w;
  out.h = box.h;
  return out;
}

/**
 * The vertical part of a computed `translate` value, px: "none" and "12px" give 0, "0px 11px" gives 11.
 * Pure; used to take a <Reveal>'s rise out of a measurement.
 */
export function translateY(value: string | null | undefined): number {
  const parts = (value ?? "").trim().split(/\s+/);
  const y = parts.length > 1 ? Number.parseFloat(parts[1]!) : 0;
  return Number.isFinite(y) ? y : 0;
}

interface Entry {
  record: Watched;
  /** The <Reveal> this element is, or sits in: its rise is not part of the element's place. */
  rise: Element | null;
  /** The element, or an ancestor, is sticky or fixed: it does not move with the page as others do. */
  floating: boolean;
  /** How many callers are watching this element; it is dropped when the last one stops. */
  count: number;
  subs: Set<() => void>;
}

/** Browser only. One watcher serves the whole sky. */
export function createBoxWatcher(): BoxWatcher {
  const entries = new Map<Element, Entry>();
  const listeners = new Set<() => void>();
  const page: PageSize = { w: window.innerWidth, h: window.innerHeight, scrollH: document.documentElement.scrollHeight };
  let destroyed = false;

  const notify = () => {
    for (const cb of listeners) cb();
  };

  const measure = (entry: Entry): boolean => {
    const { record } = entry;
    const rect = record.el.getBoundingClientRect();
    const had = record.has;
    const { x, y, w, h } = record.box;
    record.has = rect.width > 0 || rect.height > 0;
    toPageBox(rect, window.scrollX, window.scrollY, record.box as Box);
    // A box is where the element belongs, not where a <Reveal> has it mid-rise: measured part-way
    // up, it would stay up to 22 px low for good.
    if (entry.rise) record.box.y -= translateY(getComputedStyle(entry.rise).translate);
    const changed = had !== record.has || x !== record.box.x || y !== record.box.y || w !== record.box.w || h !== record.box.h;
    if (changed) for (const cb of entry.subs) cb();
    return changed;
  };

  const measurePage = (): boolean => {
    const w = document.documentElement.clientWidth;
    const h = window.innerHeight;
    const scrollH = document.documentElement.scrollHeight;
    if (w === page.w && h === page.h && scrollH === page.scrollH) return false;
    page.w = w;
    page.h = h;
    page.scrollH = scrollH;
    return true;
  };

  const measureAll = () => {
    if (destroyed) return;
    let changed = measurePage();
    for (const entry of entries.values()) changed = measure(entry) || changed;
    if (changed) notify();
  };

  // An element's own size.
  const sizes = new ResizeObserver((list) => {
    let changed = false;
    for (const item of list) {
      const entry = entries.get(item.target);
      if (entry) changed = measure(entry) || changed;
    }
    if (changed) notify();
  });
  // The page's height: anything above an element growing or shrinking moves it without resizing it.
  const body = new ResizeObserver(measureAll);
  body.observe(document.body);
  // Entering and leaving the viewport: `seen`, and a free position check on the way.
  const views = new IntersectionObserver(
    (list) => {
      let changed = false;
      for (const item of list) {
        const entry = entries.get(item.target);
        if (!entry) continue;
        if (entry.record.seen !== item.isIntersecting) {
          entry.record.seen = item.isIntersecting;
          changed = true;
        }
        changed = measure(entry) || changed;
      }
      if (changed) notify();
    },
    { rootMargin: "20% 0px 20% 0px", threshold: [0, 0.5, 1] },
  );

  window.addEventListener("resize", measureAll, { passive: true });
  void document.fonts?.ready.then(measureAll);

  // A sticky or fixed element (a docked bar) keeps its place in the window while the page scrolls,
  // so its place in the page changes with every scroll. Those few are measured again in the scroll
  // event itself: event time, never in a frame, and nothing at all when no such element is watched.
  let floating = 0;
  const isFloating = (el: Element): boolean => {
    for (let node: Element | null = el; node && node !== document.body; node = node.parentElement) {
      const position = getComputedStyle(node).position;
      if (position === "fixed" || position === "sticky") return true;
    }
    return false;
  };
  const onScroll = () => {
    if (floating === 0) return;
    for (const entry of entries.values()) if (entry.floating) measure(entry);
  };
  window.addEventListener("scroll", onScroll, { passive: true });

  return {
    page,
    watch(el, onChange) {
      let entry = entries.get(el);
      if (!entry) {
        entry = { record: { el, box: { x: 0, y: 0, w: 0, h: 0 }, has: false, seen: false }, rise: el.closest(".reveal"), floating: isFloating(el), count: 0, subs: new Set() };
        if (entry.floating) floating++;
        entries.set(el, entry);
        sizes.observe(el);
        views.observe(el);
        measure(entry);
      }
      const held = entry;
      held.count++;
      if (onChange) held.subs.add(onChange);
      let stopped = false;
      return {
        record: held.record,
        stop: () => {
          if (stopped) return;
          stopped = true;
          if (onChange) held.subs.delete(onChange);
          if (--held.count > 0 || entries.get(el) !== held) return;
          if (held.floating) floating--;
          entries.delete(el);
          sizes.unobserve(el);
          views.unobserve(el);
        },
      };
    },
    measureAll,
    subscribe(cb) {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    destroy() {
      destroyed = true;
      sizes.disconnect();
      body.disconnect();
      views.disconnect();
      window.removeEventListener("resize", measureAll);
      window.removeEventListener("scroll", onScroll);
      entries.clear();
      listeners.clear();
    },
  };
}
