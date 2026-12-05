import Link from "next/link";
import { buttonClass } from "@/components/ui/Button";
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
    <main className="mx-auto w-full max-w-page px-4 py-6 lg:px-gutter lg:py-8">
      <div className="max-w-measure space-y-4">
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
    </main>
  );
}
