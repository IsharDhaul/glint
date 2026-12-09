// The night sky (docs/design/DUNE.md §6): four telescope photographs, graded once to the Dune
// palette by web/scripts/grade-sky.py and committed under public/sky. Sources, credits and usage
// terms are in public/sky/CREDITS.md and docs/decisions/WT-57.md; the footer carries SKY_CREDIT.

export const SKY = {
  cliffs: "The Cosmic Cliffs in the Carina Nebula (Webb)",
  orion: "The Orion Nebula (Spitzer and Hubble)",
  lagoon: "The Lagoon Nebula (Hubble)",
  cluster: "The globular cluster NGC 362 (Hubble)",
} as const;

export type SkyImage = keyof typeof SKY;

export const skySrc = (name: SkyImage): string => `/sky/${name}.jpg`;

/** The footer's one line of credit (DUNE.md §6). */
export const SKY_CREDIT = "Sky: NASA, ESA, CSA, STScI, JPL-Caltech";

/**
 * Where a backdrop sits: the name of a page's header band. It picks no photo (every header shows
 * the Cliffs, DUNE.md §6); it names the band for the shared-element morph between pages and for
 * tests (`data-backdrop`). A page and the pages under it share one name, so the band morphs
 * between them (the screener and a company; the pitch list and a pitch).
 */
export const PLACES = [
  "filing",
  "library",
  "saved",
  "presets",
  "metrics",
  "about",
  "settings",
  "lab",
  // Lamplight's names, kept only where a file WT-62 does not own still passes them: Home (WT-59
  // rebuilds it), the hidden call reader (WT-61), the dev pages and layout/nav.ts's Library doors.
  // Four of them (screener-floor, research-rings, pitch-clearing, fund-canopy) are also what the
  // screener, research, pitch and fund pages pass, because Home's steps morph into those pages'
  // headers by name: both sides have to change in one edit. Whoever next edits those files
  // retires the name here.
  "home-hero",
  "home-closing",
  "home-fern",
  "home-river-aerial",
  "home-trunks",
  "home-teal-mist",
  "home-tall-trees",
  "screener-floor",
  "research-rings",
  "pitch-clearing",
  "calls-mist",
  "room-mushrooms",
  "fund-canopy",
  "library-old-growth",
  "saved-trail",
  "presets-cones",
  "metrics-leaf",
  // The annual report's inner bands, until WT-62 step 3 removes them.
  "filing-falls-strip",
  "filing-stream-strip",
  "filing-stream",
  "filing-lake",
] as const;

export type Place = (typeof PLACES)[number];
