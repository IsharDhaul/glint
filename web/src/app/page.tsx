import { Home } from "@/components/home/Home";

export const metadata = { title: "Glint · Your own Analyst" };

// Home (WT-59): a prompt that opens the page that does the work, and four exhibits of real work.
// Old screener links (/?s=…) are redirected to /screener in next.config.ts before this page is reached.
export default function Root() {
  return <Home />;
}
