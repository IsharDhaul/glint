"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useId, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Skeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/States";
import { notify } from "@/components/ui/Toast";
import { ApiError } from "@/lib/api/client";
import { useAddWatchlistItem, useCreateWatchlist, useWatchlists } from "@/lib/api/hooks";
import { formatCount } from "@/lib/format";

const FIELD = "h-ctl w-full rounded-control border border-line-strong bg-ground px-3 text-label text-ink placeholder:text-muted";

/** Keys typed in a field, a menu or a dialog belong to it, not to a page shortcut. */
const typing = (t: EventTarget | null) => (t as HTMLElement | null)?.closest("input, textarea, select, [contenteditable], [role=dialog], [role=menu]") != null;

/**
 * "Add to watchlist" on a company's pages (HANDOFF.md §5, W): choose one of the user's lists or
 * make one, and the company is on it. Adding to a list a company is already on changes nothing.
 * W opens the same dialog from anywhere on the page outside a text field. This writes to the user
 * database, so it only ever runs from a press, never on load.
 */
export function AddToWatchlist({ ticker }: { ticker: string }) {
  const [open, setOpen] = useState(false);
  const router = useRouter();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() !== "w" || e.metaKey || e.ctrlKey || e.altKey || e.repeat || typing(e.target)) return;
      e.preventDefault();
      setOpen(true);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  const done = useCallback(
    (listName: string, already: boolean) => {
      setOpen(false);
      notify(already ? `${ticker} was already on ${listName}` : `Added ${ticker} to ${listName}`, { action: { label: "Open Saved", onClick: () => router.push("/saved") } });
    },
    [ticker, router],
  );

  return (
    <>
      <button
        type="button"
        aria-keyshortcuts="w"
        onClick={() => setOpen(true)}
        className="inline-flex h-ctl items-center gap-2 rounded-control border border-line-strong bg-paper px-3 text-label text-ink-soft hover:border-ink-soft">
        Add to watchlist
        <kbd aria-hidden className="hidden rounded-control border border-line-strong px-1 text-meta sm:inline-block">
          W
        </kbd>
      </button>
      <Dialog open={open} onOpenChange={setOpen} title={`Add ${ticker} to a watchlist`} description="A watchlist is a named list of companies to keep an eye on. It lives on your computer.">
        {open && <Chooser ticker={ticker} onDone={done} />}
      </Dialog>
    </>
  );
}

function Chooser({ ticker, onDone }: { ticker: string; onDone: (listName: string, already: boolean) => void }) {
  const lists = useWatchlists();
  const add = useAddWatchlistItem();
  const create = useCreateWatchlist();
  const [name, setName] = useState("");
  const id = useId();
  const [failure, setFailure] = useState<string | null>(null);
  const fail = (e: unknown) => setFailure(e instanceof ApiError ? e.message : "It wasn't added. Try again.");

  // A list made by "Make it and add" whose add then failed: trying again adds to it, not to a second one.
  const [made, setMade] = useState<{ id: string; name: string } | null>(null);

  const put = (listId: string, listName: string, already = false) => {
    setFailure(null);
    add.mutate({ id: listId, ticker }, { onSuccess: () => onDone(listName, already), onError: fail });
  };
  const make = (e: FormEvent) => {
    e.preventDefault();
    const n = name.trim();
    if (!n || create.isPending || add.isPending) return;
    if (made && made.name === n) return put(made.id, made.name);
    setFailure(null);
    create.mutate(n, {
      onSuccess: (res) => {
        setMade({ id: res.watchlist.id, name: res.watchlist.name });
        put(res.watchlist.id, res.watchlist.name);
      },
      onError: fail,
    });
  };
  const busy = add.isPending || create.isPending;

  return (
    <div className="space-y-4">
      {lists.error ? (
        <ErrorState source="Your watchlists" onRetry={() => void lists.refetch()} />
      ) : !lists.data ? (
        <Skeleton shape="block" className="h-20" />
      ) : lists.data.watchlists.length === 0 ? (
        <p className="text-label text-ink-soft">You have no watchlists yet. Name one below and {ticker} goes on it.</p>
      ) : (
        <ul aria-label="Your watchlists" className="divide-y divide-line rounded-control border border-line">
          {lists.data.watchlists.map((w) => {
            const there = w.items.some((i) => i.ticker.toUpperCase() === ticker.toUpperCase());
            return (
              <li key={w.id}>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => put(w.id, w.name, there)}
                  className="flex min-h-touch w-full items-center justify-between gap-3 px-3 py-2 text-left text-label hover:bg-dune disabled:opacity-50 md:min-h-ctl">
                  <span className="min-w-0 truncate text-ink">{w.name}</span>
                  <span className="shrink-0 text-meta text-muted">
                    {there ? `${ticker} is already on it` : `${formatCount(w.items.length)} ${w.items.length === 1 ? "company" : "companies"}`}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
      <form onSubmit={make} className="space-y-2">
        <label htmlFor={id} className="text-label text-ink">
          Or start a new watchlist
        </label>
        <div className="flex gap-2">
          <input id={id} value={name} onChange={(e) => setName(e.target.value)} maxLength={120} autoComplete="off" placeholder="Name" className={FIELD} />
          <Button type="submit" variant="primary" disabled={!name.trim() || busy} className="shrink-0">
            Make it and add
          </Button>
        </div>
      </form>
      {failure && (
        <p role="alert" className="text-label text-neg">
          {failure}
        </p>
      )}
    </div>
  );
}
