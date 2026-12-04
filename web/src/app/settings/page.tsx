import { StubPage } from "@/components/layout/StubPage";

// Stub registered by WT-23; WT-34 builds the page. Theme and density live in the band's
// Settings menu until then.
export const metadata = { title: "Settings · Glint" };

export default function SettingsPage() {
  return <StubPage route="/settings" />;
}
