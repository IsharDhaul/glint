import { loadMeta } from "@/lib/api/meta";

export const dynamic = "force-dynamic";

// Placeholder (WT-00): proves the web → API → build wiring. WT-05 builds the real screen.
export default async function Home() {
  const result = await loadMeta();
  return (
    <main className="mx-auto max-w-3xl space-y-6 p-8">
      <header className="flex items-baseline justify-between border-b border-line pb-4">
        <h1 className="text-2xl font-semibold text-accent">Glint</h1>
        <p className="text-sm text-muted">Educational tool. Not investment advice.</p>
      </header>

      {!result.ok ? (
        <p role="alert" className="rounded border border-warn bg-surface p-4 text-warn">
          {result.reason}
        </p>
      ) : (
        <section aria-labelledby="build" className="space-y-4">
          {result.meta.synthetic && (
            <p role="status" className="rounded bg-warn px-4 py-2 font-medium text-bg">
              Synthetic data: these are not real companies or numbers.
            </p>
          )}
          <h2 id="build" className="text-lg font-medium">
            Current build
          </h2>
          <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2 rounded bg-surface p-4">
            <dt className="text-muted">Build</dt>
            <dd className="font-mono">{result.meta.build_id ?? "—"}</dd>
            <dt className="text-muted">Built</dt>
            <dd>{result.meta.built_at ?? "—"}</dd>
            <dt className="text-muted">Fundamentals as of</dt>
            <dd>{result.meta.as_of.fundamentals ?? "—"}</dd>
            <dt className="text-muted">Prices as of</dt>
            <dd>{result.meta.as_of.prices ?? "—"}</dd>
            <dt className="text-muted">Companies</dt>
            <dd>{result.meta.universe_counts?.companies.toLocaleString("en-US") ?? "—"}</dd>
            <dt className="text-muted">Source</dt>
            <dd>{result.source === "mock" ? "mock JSON (web/mocks)" : "API"}</dd>
          </dl>
          {result.meta.warnings.length > 0 && (
            <ul className="list-disc pl-6 text-sm text-muted">
              {result.meta.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          )}
        </section>
      )}
    </main>
  );
}
