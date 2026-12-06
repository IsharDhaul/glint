import { StubPage } from "@/components/layout/StubPage";

// Stub: the annual report page needs an API route over `glint text` first (docs/decisions/WT-45.md).
export const metadata = { title: "Annual report · Glint" };

export default function FilingPage() {
  return <StubPage route="/research/[ticker]/filing" />;
}
