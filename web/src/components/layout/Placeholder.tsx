/** Temporary page body for routes whose content lands in a later WT-05 step. */
export function Placeholder({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <main className="mx-auto max-w-3xl space-y-2 px-4 py-8">
      <h1 className="text-2xl font-semibold">{title}</h1>
      <div className="text-sm text-muted">{children}</div>
    </main>
  );
}
