import { StubPage } from "@/components/layout/StubPage";

// Stub; WT-51 builds the page on the saved-screens API (docs/design/HANDOFF.md §7).
export const metadata = { title: "Saved screens · Glint" };

export default function SavedPage() {
  return <StubPage route="/saved" />;
}
