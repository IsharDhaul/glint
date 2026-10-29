import { Placeholder } from "@/components/layout/Placeholder";

export default async function Page({ params }: { params: Promise<{ ticker: string }> }) {
  const { ticker } = await params;
  return (
    <Placeholder title={decodeURIComponent(ticker).toUpperCase()}>The full company page arrives in WT-05 step 9.</Placeholder>
  );
}
