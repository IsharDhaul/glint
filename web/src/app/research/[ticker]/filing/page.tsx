import type { Metadata } from "next";
import { FilingView } from "@/components/filing/FilingView";

export async function generateMetadata({ params }: { params: Promise<{ ticker: string }> }): Promise<Metadata> {
  const { ticker } = await params;
  return { title: `${decodeURIComponent(ticker).toUpperCase()} annual report · Glint` };
}

export default async function FilingPage({ params }: { params: Promise<{ ticker: string }> }) {
  const { ticker } = await params;
  return <FilingView ticker={decodeURIComponent(ticker).toUpperCase()} />;
}
