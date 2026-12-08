import { notFound } from "next/navigation";
import { CallIndex } from "@/components/calls/CallIndex";
import { callsEnabled } from "@/lib/features";

export const metadata = callsEnabled() ? { title: "Calls · Glint" } : {};

// Hidden behind NEXT_PUBLIC_GLINT_CALLS (WT-61, DUNE.md D8): off, the route is not found.
export default function CallsPage() {
  if (!callsEnabled()) notFound();
  return <CallIndex />;
}
