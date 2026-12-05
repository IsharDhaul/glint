import Link from "next/link";
import { buttonClass } from "@/components/ui/Button";
import { Figure } from "@/components/ui/Figure";
import { STUBS } from "./nav";

/**
 * A route registered ahead of its page (PLAN.md §4.9): it says which worktree builds it and
 * offers the next useful action instead of a blank screen. No illustrative numbers.
 */
export function StubPage({ route }: { route: keyof typeof STUBS }) {
  const stub = STUBS[route];
  if (!stub) throw new Error(`no stub registered for ${route}`);
  return (
    // The statement on the ground under a firm rule, then the one useful action (no ghost box).
    <main className="mx-auto grid w-full max-w-page gap-x-16 gap-y-8 px-4 py-6 md:grid-cols-[minmax(0,36rem)_14rem] md:items-start lg:px-gutter lg:py-8">
      <div className="space-y-4">
        <h1 className="text-title font-semibold text-ink">{stub.title}</h1>
        <section aria-label="Not built yet" className="space-y-3 border-t-2 border-rule pt-4">
          <p className="text-prose text-ink-soft">{stub.what}</p>
          <p className="text-label text-muted">
            This page isn&apos;t built yet. <span className="font-medium text-ink-soft">{stub.builtIn}</span> builds it (see PLAN.md §5.2).
          </p>
          <p className="pt-2">
            <Link href="/screener" className={buttonClass("secondary")}>
              Run a screen in the meantime
            </Link>
          </p>
        </section>
      </div>
      {/* The page's line figure, the same one Home shows beside it: an empty state's picture. */}
      <Figure name={stub.figure} on="ground" className="w-40 md:mt-12 md:w-56" />
    </main>
  );
}
