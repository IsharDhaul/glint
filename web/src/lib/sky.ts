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
  "screener",
  "research",
  "filing",
  "pitch",
  "fund",
  "library",
  "saved",
  "presets",
  "metrics",
  "about",
  "settings",
  "lab",
  // Home's one band (its other six went when WT-59 rebuilt Home), and Lamplight's names, kept only
  // where a file WT-62 does not own still passes them: the hidden call reader (WT-61), the dev
  // pages (the kitchen sink passes research-rings and room-mushrooms) and layout/nav.ts's Library
  // doors. Whoever next edits those files retires the name here.
  "home-hero",
  "research-rings",
  "calls-mist",
  "room-mushrooms",
  "library-old-growth",
  "saved-trail",
  "presets-cones",
  "metrics-leaf",
] as const;

export type Place = (typeof PLACES)[number];
