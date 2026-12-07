// Forest photography (docs/design/HANDOFF.md §4): each page owns one part of the forest and Home
// uses all of them. Files live in public/forest as WebP, at most 250 KB each; credits are in
// public/forest/CREDITS.md and FOREST_CREDITS below (shown in the footer).

export const FOREST = {
  "home-hero": "Redwoods with light rays",
  "home-closing": "Fog with light rays",
  "home-fern": "A dark fern",
  "home-river-aerial": "A river winding through forest, from above",
  "home-trunks": "Dark trunks",
  "home-teal-mist": "Mist between trees",
  "home-tall-trees": "Tall dark trees",
  "screener-floor": "Moss and ferns on the forest floor",
  "research-rings": "Tree rings",
  "filing-falls": "A waterfall in a forest",
  "filing-falls-strip": "A waterfall over mossy rock",
  "filing-stream-strip": "A forest stream",
  "filing-stream": "A stream between dark trees",
  "filing-lake": "A still forest lake",
  "pitch-clearing": "Sunlight in a clearing",
  "calls-mist": "Mist over evergreens",
  "room-mushrooms": "Mushrooms on moss",
  "fund-canopy": "Looking up into the canopy",
  "library-old-growth": "Old-growth trunks",
  "saved-trail": "A trail through redwoods",
  "presets-cones": "Pine cones",
  "metrics-leaf": "Leaf veins",
  "settings-roots": "Roots",
} as const;

export type ForestPhoto = keyof typeof FOREST;

export const forestSrc = (name: ForestPhoto): string => `/forest/${name}.webp`;

/** Photographers, for the footer credit line (Unsplash License). */
export const FOREST_CREDITS = [
  "Landon Parenteau", "elias falero", "Jens Riesenberg", "Sophie N", "Jérémie Crausaz", "Marvin Zettl", "Anya Akbari",
  "Tom Wood", "Diego Romeo", "Intricate Explorer", "Zheng Z", "Eric Brehm", "Maarten Reinders", "Bryce Evans",
  "Lukasz Szmigiel", "Dejan Zakic", "Jesse Bauer", "Renée Nicole", "Dylan Taylor", "Robert Zunikoff", "Oscar McGlone", "Matteo Grando", "Chris Linnett",
] as const;
