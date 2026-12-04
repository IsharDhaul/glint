import { StubPage } from "@/components/layout/StubPage";

// Stub registered by WT-23; WT-32 builds the page.
export const metadata = { title: "Pitch · Glint" };

export default function PitchPage() {
  return <StubPage route="/pitches/[id]" />;
}
