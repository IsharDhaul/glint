import { redirect } from "next/navigation";
import { legacyRedirect, type PageSearchParams } from "@/components/screener/legacyUrl";

// `/` is the dashboard's route (WT-34). Until then it sends everything to the screener, and v0.1
// links (`/?s=…&t=…&d=1&c=…`) keep their query string exactly (D20, PLAN.md §10).
export default async function Home({ searchParams }: { searchParams: Promise<PageSearchParams> }) {
  const target = legacyRedirect(await searchParams);
  if (target) redirect(target);
  return null;
}
