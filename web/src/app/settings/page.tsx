import { StubPage } from "@/components/layout/StubPage";

// Stub; WT-51 builds the page (docs/design/HANDOFF.md §7). Row density lives in the top bar's
// Settings menu until then.
export const metadata = { title: "Settings · Glint" };

export default function SettingsPage() {
  return <StubPage route="/settings" />;
}
