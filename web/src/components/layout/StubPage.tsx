import Link from "next/link";
import { STUBS } from "./nav";

/**
 * A route registered ahead of its page (PLAN.md §4.9): it says which worktree builds it and
 * offers the next useful action instead of a blank screen. No illustrative numbers.
 */
export function StubPage({ route }: { route: keyof typeof STUBS }) {
  const stub = STUBS[route];
  if (!stub) throw new Error(`no stub registered for ${route}`);
  return (
    <main className="mx-auto max-w-3xl px-4 py-8">
      <h1 className="text-title font-semibold text-ink">{stub.title}</h1>
      <section aria-label="Not built yet" className="mt-4 rounded-panel border border-dashed border-line-strong bg-paper p-6">
        <p className="text-prose text-ink-soft">{stub.what}</p>
        <p className="mt-2 text-label text-muted">
          This page isn&apos;t built yet. <span className="num font-semibold text-ink-soft">{stub.builtIn}</span> builds it (see PLAN.md §5.2).
        </p>
        <p className="mt-4">
          <Link href="/screener" className="text-label text-brand underline underline-offset-2">
            Run a screen in the meantime
          </Link>
        </p>
      </section>
    </main>
  );
}
