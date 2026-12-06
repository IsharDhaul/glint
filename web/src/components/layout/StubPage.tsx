import Link from "next/link";
import { PageHeader } from "@/components/ui/PageHeader";
import { STUBS } from "./nav";

/**
 * A route registered ahead of its page (HANDOFF.md §3): it opens with the page's part of the
 * forest, says what the page will hold and which worktree builds it, and offers the next useful
 * action instead of a blank screen. No illustrative numbers.
 */
export function StubPage({ route }: { route: keyof typeof STUBS }) {
  const stub = STUBS[route];
  if (!stub) throw new Error(`no stub registered for ${route}`);
  return (
    <main>
      <PageHeader photo={stub.photo} title={stub.title} lead={stub.what} />
      <div className="mx-auto w-full max-w-290 px-4 pb-16 sm:px-10">
        <section aria-label="Not built yet" className="max-w-160 rounded-panel border border-dashed border-line-strong bg-paper p-6">
          <p className="text-label text-ink-soft">
            This page isn&apos;t built yet. <span className="num font-semibold text-ink">{stub.builtIn}</span> builds it (see docs/design/HANDOFF.md §7).
          </p>
          <p className="mt-4">
            <Link href="/screener" className="text-label text-brand underline underline-offset-2">
              Run a screen in the meantime
            </Link>
          </p>
        </section>
      </div>
    </main>
  );
}
