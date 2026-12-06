import type { Metadata } from "next";
import { CallReader } from "@/components/calls/CallReader";

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  const { id } = await params;
  return { title: `Call ${decodeURIComponent(id)} · Glint` };
}

export default async function CallPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <CallReader id={decodeURIComponent(id)} />;
}
