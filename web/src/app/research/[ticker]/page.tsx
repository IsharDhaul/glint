import { redirect } from "next/navigation";

// The research report is built in WT-45 (docs/design/HANDOFF.md §5). Until then a research link
// opens the company's screener detail, so no link lands on an empty page.
export default async function ResearchPage({ params }: { params: Promise<{ ticker: string }> }) {
  const { ticker } = await params;
  redirect(`/screener/${encodeURIComponent(decodeURIComponent(ticker))}`);
}
