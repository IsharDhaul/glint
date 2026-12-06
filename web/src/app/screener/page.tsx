import { Suspense } from "react";
import { Screener } from "@/components/screener/Screener";

export const metadata = { title: "Screener · Glint" };

export default function ScreenerPage() {
  // Suspense: the screener reads ?s= with useSearchParams.
  return (
    <Suspense>
      <Screener />
    </Suspense>
  );
}
