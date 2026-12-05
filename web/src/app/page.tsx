import { redirect } from "next/navigation";

// The screener lives at /screener; "/" becomes the home page in WT-42 (docs/design/HANDOFF.md §3).
// Until then "/" forwards to the screener, so nothing that links to "/" lands on an empty page.
export default function Root() {
  redirect("/screener");
}
