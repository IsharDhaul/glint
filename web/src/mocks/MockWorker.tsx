"use client";

import { useEffect } from "react";
import { startMockWorker } from "./browser";
import { markMockReady } from "./ready";
import { readScenario } from "./scenario";

/** Browser-only (loaded with ssr: false): starts MSW, then releases the API client's requests. */
export default function MockWorker() {
  useEffect(() => {
    // Keep the landing URL's ?mock= now: a handler only reads it at its first request, and a page
    // left before then would lose it (WT-52: ?mock=fresh came back as ok on the next page).
    readScenario();
    void startMockWorker().then(markMockReady);
  }, []);
  return null;
}
