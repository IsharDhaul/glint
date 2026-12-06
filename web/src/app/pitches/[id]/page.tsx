import { StubPage } from "@/components/layout/StubPage";

// Stub; WT-47 builds the page (docs/design/HANDOFF.md §7).
export const metadata = { title: "Pitch · Glint" };

export default function PitchPage() {
  return <StubPage route="/pitches/[id]" />;
}
