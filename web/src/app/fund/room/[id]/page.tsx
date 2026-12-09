import { DebateView } from "@/components/room/DebateView";

export const metadata = { title: "Debate · Glint" };

export default async function DebatePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const debate = decodeURIComponent(id);
  // A new debate is a new session: replay, open rows and the size you picked start over.
  return <DebateView key={debate} id={debate} />;
}
