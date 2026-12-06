import type { Metadata } from "next";
import { ResearchReport } from "@/components/research/ResearchReport";

export async function generateMetadata({ params }: { params: Promise<{ ticker: string }> }): Promise<Metadata> {
  const { ticker } = await params;
  return { title: `${decodeURIComponent(ticker).toUpperCase()} research · Glint` };
}

export default async function ResearchPage({ params }: { params: Promise<{ ticker: string }> }) {
  const { ticker } = await params;
  return <ResearchReport ticker={decodeURIComponent(ticker).toUpperCase()} />;
}
