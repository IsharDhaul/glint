import { StubPage } from "@/components/layout/StubPage";

// Stub; WT-48 builds the page (docs/design/HANDOFF.md §7).
export const metadata = { title: "Debate · Glint" };

export default function DebatePage() {
  return <StubPage route="/fund/room/[id]" />;
}
