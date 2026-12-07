import { DebateView } from "@/components/room/DebateView";

export const metadata = { title: "Debate · Glint" };

export default async function DebatePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <DebateView id={decodeURIComponent(id)} />;
}
