import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { CallReader } from "@/components/calls/CallReader";
import { callsEnabled } from "@/lib/features";

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  if (!callsEnabled()) return {};
  const { id } = await params;
  return { title: `Call ${decodeURIComponent(id)} · Glint` };
}

// Hidden behind NEXT_PUBLIC_GLINT_CALLS (WT-61, DUNE.md D8): off, the route is not found.
export default async function CallPage({ params }: { params: Promise<{ id: string }> }) {
  if (!callsEnabled()) notFound();
  const { id } = await params;
  return <CallReader id={decodeURIComponent(id)} />;
}
