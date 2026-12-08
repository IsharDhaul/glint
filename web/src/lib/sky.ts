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
 * Where a backdrop sits: the name each page gave its header or band in Lamplight, kept so pages
 * need no edit while the sky stands still. They no longer pick a photo: every header shows the
 * Cliffs (DUNE.md §6). They still name the band, for the shared-element morph between pages and
 * for tests (`data-backdrop`). WT-62 can retire them as it rolls Dune out page by page.
 */
export const PLACES = [
  "home-hero",
  "home-closing",
  "home-fern",
  "home-river-aerial",
  "home-trunks",
  "home-teal-mist",
  "home-tall-trees",
  "screener-floor",
  "research-rings",
  "filing-falls",
  "filing-falls-strip",
  "filing-stream-strip",
  "filing-stream",
  "filing-lake",
  "pitch-clearing",
  "calls-mist",
  "room-mushrooms",
  "fund-canopy",
  "library-old-growth",
  "saved-trail",
  "presets-cones",
  "metrics-leaf",
  "settings-roots",
] as const;

export type Place = (typeof PLACES)[number];
