import { PitchCanvas } from "@/components/pitch/PitchCanvas";

export const metadata = { title: "Pitch · Glint" };

export default async function PitchPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <PitchCanvas id={decodeURIComponent(id)} />;
}
