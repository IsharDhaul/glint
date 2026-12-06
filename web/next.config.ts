import type { NextConfig } from "next";

// The screener moved from "/" to "/screener" when "/" became the home page. Links shared before
// the move carry the screen in the query (?s=, ?preset=, ?t=, ?d=, ?c=): send them to the
// screener with the query kept (Next passes it through), so no saved or shared link breaks.
// Temporary (307) rather than permanent, so the move stays reversible.
const SCREENER_PARAMS = ["s", "preset", "t", "d", "c"];

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // The dev badge isn't part of Glint; compile and runtime errors still surface.
  devIndicators: false,
  async redirects() {
    return [
      ...SCREENER_PARAMS.map((key) => ({
        source: "/",
        has: [{ type: "query" as const, key }],
        destination: "/screener",
        permanent: false,
      })),
      // WT-41 moves (docs/design/HANDOFF.md §3). The company page is the screener's detail until
      // WT-45 builds the research report; then a /company link without a screen goes to /research.
      { source: "/company/:ticker", destination: "/screener/:ticker", permanent: false },
      { source: "/room", destination: "/fund/room", permanent: false },
      { source: "/room/:id", destination: "/fund/room/:id", permanent: false },
    ];
  },
};

export default nextConfig;
