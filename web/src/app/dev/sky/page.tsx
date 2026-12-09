import type { Metadata } from "next";
import { Suspense } from "react";
import { SkyLab } from "./SkyLab";

export const metadata: Metadata = { title: "Sky · Glint" };

// Dev page for the moving sky (WT-58, docs/design/MOTION.md). Nothing here is data: it is a stage
// for the focus registry, <Reveal>, declared acts and the working-state API until Home (WT-59) and
// the other pages (WT-62) use them. web/e2e/sky.spec.ts runs against it.
export default function Page() {
  return (
    <Suspense>
      <SkyLab />
    </Suspense>
  );
}
