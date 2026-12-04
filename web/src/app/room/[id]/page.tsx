import { StubPage } from "@/components/layout/StubPage";

// Stub registered by WT-23; WT-34 builds the page.
export const metadata = { title: "Debate · Glint" };

export default function DebatePage() {
  return <StubPage route="/room/[id]" />;
}
