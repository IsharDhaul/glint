import { Home } from "@/components/home/Home";

export const metadata = { title: "Glint · Your personal agentic hedge fund" };

// Home (docs/design/HANDOFF.md §5, WT-42). Old screener links (/?s=…) are redirected to
// /screener in next.config.ts before this page is reached.
export default function Root() {
  return <Home />;
}
