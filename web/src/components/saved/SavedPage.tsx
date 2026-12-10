"use client";

import { useSkyOpen } from "@/components/sky/useSkyActs";
import Link from "next/link";
import { type ChangeEvent, type FormEvent, useId, useMemo, useRef, useState } from "react";
import { useSkyFocus } from "@/components/sky/useSkyFocus";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { PageHeader } from "@/components/ui/PageHeader";
import { Reveal } from "@/components/ui/Reveal";
import { Skeleton } from "@/components/ui/Skeleton";
import { EmptyState, ErrorState } from "@/components/ui/States";
import { notify } from "@/components/ui/Toast";
import { DateText, Ticker } from "@/components/ui/Type";
import { ApiError } from "@/lib/api/client";
import {
  useAddWatchlistItem,
  useCreateWatchlist,
  useDeleteScreen,
  useDeleteWatchlist,
  useExportScreens,
  useImportScreens,
  useMetrics,
  useNoteWatchlistItem,
  useRemoveWatchlistItem,
  useRenameScreen,
  useRenameWatchlist,
  useSavedScreens,
  useScreenDiff,
  useScreenRuns,
  useWatchlists,
} from "@/lib/api/hooks";
import type { components } from "@/lib/api/types";
import { formatCount, formatDate } from "@/lib/format";
import { recordOpened } from "@/lib/recent";
import { change, filterLine, reasons, type SavedScreen, trail, type TrailStep, type Watchlist } from "@/lib/saved";
import { metricMap } from "@/lib/screen/describe";
import type { MetricDefinition, Screen } from "@/lib/screen/types";
import { screenParam } from "@/lib/screen/url";

const FIELD = "h-ctl w-full rounded-control border border-line-strong bg-well px-3 text-label text-ink placeholder:text-muted";
const ROW = "block w-full rounded-control border-t border-line px-4 py-3.5 text-left transition-colors duration-150 ease-out hover:bg-dune/40 aria-[current]:bg-dune aria-[current]:shadow-[inset_2px_0_0_var(--hand)]";
// The two lists sit on a card (DUNE.md §3, 86% over the sky), so their counts are never straight on the sky.
const LIST_CARD = "overflow-hidden rounded-panel bg-paper-sky shadow-card ring-1 ring-line [&>li:first-child>button]:border-t-0";
const SHOWN_TICKERS = 8;

type Selected = { kind: "screen" | "watchlist"; id: string };
type Defs = Map<string, MetricDefinition>;

const openHref = (s: SavedScreen) => {
  const p = screenParam(s.screen as Screen);
  return p ? `/screener?s=${p}` : "/screener";
};

/** "+3 −1 since the last build", from the screen's two newest runs. */
function ChangeBadge({ id }: { id: string }) {
  const runs = useScreenRuns(id);
  if (!runs.data) return <span className="text-muted">…</span>;
  const c = change(runs.data.runs);
  if (!c) return <span>first run</span>;
  if (c.joined === 0 && c.left === 0) return <span>no change</span>;
  return (
    <span>
      {c.joined > 0 && <span className="num text-pos">+{formatCount(c.joined)}</span>} {c.left > 0 && <span className="num text-neg">−{formatCount(c.left)}</span>} since the last build
    </span>
  );
}

function Tickers({ label, tickers, tone }: { label: string; tickers: string[]; tone: "text-pos" | "text-neg" }) {
  if (tickers.length === 0) return null;
  const more = tickers.length - SHOWN_TICKERS;
  return (
    <p className="mt-1 text-label">
      <span className={tone}>{label}:</span>{" "}
      {tickers.slice(0, SHOWN_TICKERS).map((t, i) => (
        <span key={t}>
          {i > 0 && ", "}
          <Link href={`/screener/${encodeURIComponent(t)}`} className="underline decoration-line-strong underline-offset-2 hover:decoration-ink">
            <Ticker>{t}</Ticker>
          </Link>
        </span>
      ))}
      {more > 0 && <span className="text-muted"> and {formatCount(more)} more</span>}
    </p>
  );
}

/** One marker on the trail: when the screen ran, how many passed, who joined and who left. */
function Step({ step, latest }: { step: TrailStep; latest: boolean }) {
  return (
    <li className="relative pb-6 pl-9 last:pb-0">
      <span aria-hidden className={`absolute top-1 left-1 size-3.5 rounded-full ring-2 ring-brand ${latest ? "bg-brand" : "bg-ground"}`} />
      <p className="flex flex-wrap items-baseline gap-x-4">
        <DateText iso={step.run.run_at} className="font-semibold text-ink">
          {formatDate(step.run.run_at)}
        </DateText>
        <span className="num text-ink-soft">
          {formatCount(step.run.total)} {step.run.total === 1 ? "company" : "companies"}
        </span>
      </p>
      {step.first ? (
        <p className="mt-1 text-meta text-muted">First run</p>
      ) : step.joined.length === 0 && step.left.length === 0 ? (
        <p className="mt-1 text-meta text-muted">No change</p>
      ) : (
        <>
          <Tickers label="In" tickers={step.joined} tone="text-pos" />
          <Tickers label="Out" tickers={step.left} tone="text-neg" />
        </>
      )}
    </li>
  );
}

const failed = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

/** A dialog with one text field: a new name, or a note. `multiline` makes it a note. */
function TextDialog({
  open,
  onOpenChange,
  title,
  description,
  label,
  initial,
  submitLabel,
  maxLength,
  multiline = false,
  allowEmpty = false,
  pending,
  error,
  onSubmit,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  label: string;
  initial: string;
  submitLabel: string;
  maxLength: number;
  multiline?: boolean;
  allowEmpty?: boolean;
  pending: boolean;
  error: string | null;
  onSubmit: (text: string) => void;
}) {
  const [text, setText] = useState(initial);
  const id = useId();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const t = text.trim();
    if (pending || (!allowEmpty && !t)) return;
    onSubmit(t);
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={title} description={description}>
      <form onSubmit={submit} className="space-y-3">
        <label htmlFor={id} className="text-label text-ink">
          {label}
        </label>
        {multiline ? (
          <textarea id={id} value={text} onChange={(e) => setText(e.target.value)} maxLength={maxLength} rows={4} className="w-full rounded-control border border-line-strong bg-well px-3 py-2 text-label text-ink" />
        ) : (
          <input id={id} value={text} onChange={(e) => setText(e.target.value)} maxLength={maxLength} autoComplete="off" className={FIELD} />
        )}
        {error && (
          <p role="alert" className="text-label text-neg">
            {error}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={pending || (!allowEmpty && !text.trim()) || text.trim() === initial.trim()}>
            {submitLabel}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/** Deleting needs the exact name typed back, as the API does. */
function DeleteDialog({ open, onOpenChange, kind, name, consequence, pending, error, onConfirm }: { open: boolean; onOpenChange: (open: boolean) => void; kind: "screen" | "watchlist"; name: string; consequence: string; pending: boolean; error: string | null; onConfirm: () => void }) {
  const [typed, setTyped] = useState("");
  const id = useId();
  const noun = kind === "screen" ? "Screen" : "Watchlist";
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={`Delete ${name}?`} description={`${consequence} Type its name to confirm.`}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (typed === name && !pending) onConfirm();
        }}
        className="space-y-3"
      >
        <label htmlFor={id} className="text-label text-ink">
          {noun} name
        </label>
        <input id={id} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" className={FIELD} />
        {error && (
          <p role="alert" className="text-label text-neg">
            {error}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button onClick={() => onOpenChange(false)}>Keep it</Button>
          <Button type="submit" variant="primary" disabled={typed !== name || pending}>
            Delete {kind}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/** Rename and delete for one saved screen. */
function ScreenActions({ screen, onDeleted }: { screen: SavedScreen; onDeleted: () => void }) {
  const [open, setOpen] = useState<"rename" | "delete" | null>(null);
  const rename = useRenameScreen();
  const del = useDeleteScreen();
  return (
    <>
      <Button variant="ghost" onClick={() => (rename.reset(), setOpen("rename"))}>
        Rename
      </Button>
      <Button variant="ghost" onClick={() => (del.reset(), setOpen("delete"))}>
        Delete
      </Button>
      {open === "rename" && (
        <TextDialog
          open
          onOpenChange={() => setOpen(null)}
          title="Rename this screen"
          description="Its filters and run history stay as they are."
          label="Name"
          initial={screen.name}
          submitLabel="Rename"
          maxLength={120}
          pending={rename.isPending}
          error={rename.error ? failed(rename.error, "The screen wasn't renamed. Try again.") : null}
          onSubmit={(name) => rename.mutate({ id: screen.id, name }, { onSuccess: () => setOpen(null) })}
        />
      )}
      {open === "delete" && (
        <DeleteDialog
          open
          onOpenChange={() => setOpen(null)}
          kind="screen"
          name={screen.name}
          consequence="This removes the screen and its run history for good."
          pending={del.isPending}
          error={del.error ? failed(del.error, "The screen wasn't deleted. Try again.") : null}
          onConfirm={() =>
            del.mutate(
              { id: screen.id, name: screen.name },
              {
                onSuccess: () => {
                  setOpen(null);
                  notify(`Deleted ${screen.name}`);
                  onDeleted();
                },
              },
            )
          }
        />
      )}
    </>
  );
}

/** One screen's run history as markers along a dashed trail, newest at the top, and why the latest run changed. */
function ScreenTrail({ screen, defs, onDeleted }: { screen: SavedScreen; defs: Defs; onDeleted: () => void }) {
  const runs = useScreenRuns(screen.id);
  const diff = useScreenDiff(screen.id);
  const steps = runs.data ? trail(runs.data.runs) : [];
  const why = diff.data ? reasons(diff.data.diff, defs) : [];
  return (
    <Reveal as="section" aria-labelledby="saved-trail-h" className="rounded-panel border border-line bg-paper p-6 shadow-card">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h2 id="saved-trail-h" className="font-display text-title font-medium text-ink">
          {screen.name}, run by run
        </h2>
        <div className="flex gap-2">
          <ScreenActions screen={screen} onDeleted={onDeleted} />
          <Link href={openHref(screen)} className="inline-flex h-ctl items-center rounded-control bg-brand px-3 text-label font-medium text-on-brand hover:bg-brand/90">
            Open in the screener
          </Link>
        </div>
      </div>
      <p className="mt-2 text-label text-ink-soft">{filterLine(screen.screen as Screen, defs)}</p>
      {runs.error ? (
        <div className="mt-4">
          <ErrorState source="This screen's runs" onRetry={() => void runs.refetch()} />
        </div>
      ) : !runs.data ? (
        <div role="status" aria-label="Loading runs" className="mt-5">
          <Skeleton shape="block" className="h-40" />
        </div>
      ) : steps.length === 0 ? (
        <p className="mt-5 text-label text-ink-soft">This screen hasn&apos;t run yet. It runs when a build is ready.</p>
      ) : (
        <div className="relative mt-6">
          <span aria-hidden className="absolute top-2 bottom-3 left-[0.6875rem] border-l-2 border-dashed border-brand/50" />
          <ol aria-label={`${screen.name}: runs, newest first`} className="relative">
            {steps.map((s, i) => (
              <Step key={s.run.id} step={s} latest={i === 0} />
            ))}
          </ol>
        </div>
      )}
      {diff.data && !diff.data.diff.comparable && <p className="mt-5 text-meta text-muted">The filters were edited between the last two runs, so who joined and left reflects the edit as well as the data.</p>}
      {why.length > 0 && (
        <div className="mt-6 border-t border-line pt-4">
          <h3 className="text-label font-semibold text-ink">Why, at the latest run</h3>
          <ul aria-label="Why the latest run changed" className="mt-2 space-y-1.5 text-label text-ink-soft">
            {why.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
      )}
    </Reveal>
  );
}

/** One watchlist: its companies, each with its note, and a field to add one by ticker. */
function WatchlistPanel({ list, onDeleted }: { list: Watchlist; onDeleted: () => void }) {
  const [ticker, setTicker] = useState("");
  const [open, setOpen] = useState<"rename" | "delete" | { note: string } | null>(null);
  const add = useAddWatchlistItem();
  const remove = useRemoveWatchlistItem();
  const rename = useRenameWatchlist();
  const del = useDeleteWatchlist();
  const note = useNoteWatchlistItem();
  const noting = open !== null && typeof open === "object" ? list.items.find((i) => i.ticker === open.note) : undefined;
  const id = useId();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const t = ticker.trim();
    if (!t || add.isPending) return;
    add.mutate({ id: list.id, ticker: t }, { onSuccess: () => setTicker("") });
  };
  return (
    <Reveal as="section" aria-labelledby="saved-list-h" className="rounded-panel border border-line bg-paper p-6 shadow-card">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h2 id="saved-list-h" className="font-display text-title font-medium text-ink">
          {list.name}
        </h2>
        <div className="flex gap-2">
          <Button variant="ghost" onClick={() => (rename.reset(), setOpen("rename"))}>
            Rename
          </Button>
          <Button variant="ghost" onClick={() => (del.reset(), setOpen("delete"))}>
            Delete
          </Button>
        </div>
      </div>
      {list.items.length === 0 ? (
        <p className="mt-3 text-label text-ink-soft">No companies on this list yet. Add one by its ticker.</p>
      ) : (
        <ul aria-label={`${list.name}: companies`} className="mt-4 divide-y divide-line border-y border-line">
          {list.items.map((item) => (
            <li key={item.ticker} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2.5">
              <Link href={`/screener/${encodeURIComponent(item.ticker)}`} className="font-semibold text-brand underline-offset-2 hover:underline">
                <Ticker>{item.ticker}</Ticker>
              </Link>
              <span className="min-w-0 flex-1 text-label text-ink-soft">{item.note}</span>
              <span className="text-meta text-muted">
                Added <DateText iso={item.added_at}>{formatDate(item.added_at)}</DateText>
              </span>
              <Button variant="ghost" aria-label={`${item.note ? "Edit the note on" : "Add a note to"} ${item.ticker}`} onClick={() => (note.reset(), setOpen({ note: item.ticker }))}>
                {item.note ? "Edit note" : "Add note"}
              </Button>
              <Button variant="ghost" aria-label={`Remove ${item.ticker} from ${list.name}`} disabled={remove.isPending} onClick={() => remove.mutate({ id: list.id, ticker: item.ticker })}>
                Remove
              </Button>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={submit} className="mt-4 flex flex-wrap items-end gap-2">
        <div className="min-w-40 flex-1">
          <label htmlFor={id} className="text-label text-ink">
            Add a company by ticker
          </label>
          <input id={id} value={ticker} onChange={(e) => setTicker(e.target.value)} maxLength={12} autoComplete="off" autoCapitalize="characters" className={`mt-1 ${FIELD}`} />
        </div>
        <Button type="submit" disabled={!ticker.trim() || add.isPending}>
          Add
        </Button>
      </form>
      {add.error && (
        <p role="alert" className="mt-2 text-label text-neg">
          {add.error instanceof ApiError ? add.error.message : "The company wasn't added. Try again."}
        </p>
      )}
      {open === "rename" && (
        <TextDialog
          open
          onOpenChange={() => setOpen(null)}
          title="Rename this watchlist"
          description="Its companies and notes stay as they are."
          label="Name"
          initial={list.name}
          submitLabel="Rename"
          maxLength={120}
          pending={rename.isPending}
          error={rename.error ? failed(rename.error, "The watchlist wasn't renamed. Try again.") : null}
          onSubmit={(name) => rename.mutate({ id: list.id, name }, { onSuccess: () => setOpen(null) })}
        />
      )}
      {open === "delete" && (
        <DeleteDialog
          open
          onOpenChange={() => setOpen(null)}
          kind="watchlist"
          name={list.name}
          consequence="This removes the list and its notes for good. The companies themselves are untouched."
          pending={del.isPending}
          error={del.error ? failed(del.error, "The watchlist wasn't deleted. Try again.") : null}
          onConfirm={() =>
            del.mutate(
              { id: list.id, name: list.name },
              {
                onSuccess: () => {
                  setOpen(null);
                  notify(`Deleted ${list.name}`);
                  onDeleted();
                },
              },
            )
          }
        />
      )}
      {noting && (
        <TextDialog
          open
          onOpenChange={() => setOpen(null)}
          title={`Note on ${noting.ticker}`}
          description="Your own words, kept with this list. Leave it empty to clear the note."
          label="Note"
          initial={noting.note ?? ""}
          submitLabel="Save note"
          maxLength={2000}
          multiline
          allowEmpty
          pending={note.isPending}
          error={note.error ? failed(note.error, "The note wasn't saved. Try again.") : null}
          onSubmit={(text) => note.mutate({ id: list.id, ticker: noting.ticker, note: text || null }, { onSuccess: () => setOpen(null) })}
        />
      )}
    </Reveal>
  );
}

/** Export every saved screen as a file, or add the screens from one. */
function Portability({ count }: { count: number }) {
  const exporter = useExportScreens();
  const importer = useImportScreens();
  const file = useRef<HTMLInputElement>(null);
  const download = () =>
    exporter.mutate(undefined, {
      onSuccess: (body) => {
        const url = URL.createObjectURL(new Blob([JSON.stringify(body, null, 2)], { type: "application/json" }));
        const a = document.createElement("a");
        a.href = url;
        a.download = "glint-saved-screens.json";
        a.click();
        URL.revokeObjectURL(url);
      },
      onError: (e) => notify("The screens weren't exported", { description: failed(e, "Try again.") }),
    });
  const chosen = async (e: ChangeEvent<HTMLInputElement>) => {
    const picked = e.target.files?.[0];
    e.target.value = "";
    if (!picked) return;
    let body: components["schemas"]["SavedScreensExport"];
    try {
      body = JSON.parse(await picked.text()) as components["schemas"]["SavedScreensExport"];
    } catch {
      return notify("That file isn't a Glint export", { description: "It couldn't be read as JSON." });
    }
    importer.mutate(body, {
      onSuccess: (res) => notify(`Imported ${res.screens.length === 1 ? "1 screen" : `${formatCount(res.screens.length)} screens`}`),
      onError: (err) => notify("Nothing was imported", { description: failed(err, "The file isn't a Glint saved-screens export.") }),
    });
  };
  return (
    <p className="mt-3 flex flex-wrap items-center gap-2 text-meta text-muted">
      <Button variant="ghost" disabled={count === 0 || exporter.isPending} onClick={download}>
        Export screens
      </Button>
      <Button variant="ghost" disabled={importer.isPending} onClick={() => file.current?.click()}>
        Import screens
      </Button>
      <input ref={file} type="file" accept="application/json,.json" aria-label="A Glint saved-screens file" className="sr-only" tabIndex={-1} onChange={(e) => void chosen(e)} />
      <span>A file holds names and filters, not run history. Importing always adds new screens.</span>
    </p>
  );
}

function NewWatchlist({ onCreated }: { onCreated: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const create = useCreateWatchlist();
  const id = useId();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim() || create.isPending) return;
    create.mutate(name.trim(), {
      onSuccess: (res) => {
        setOpen(false);
        setName("");
        onCreated(res.watchlist.id);
      },
    });
  };
  return (
    <>
      <Button onClick={() => setOpen(true)}>New watchlist</Button>
      <Dialog open={open} onOpenChange={setOpen} title="New watchlist" description="A named list of companies to keep an eye on.">
        <form onSubmit={submit} className="space-y-3">
          <label htmlFor={id} className="text-label text-ink">
            Name
          </label>
          <input id={id} value={name} onChange={(e) => setName(e.target.value)} maxLength={120} autoComplete="off" className={FIELD} />
          {create.error && (
            <p role="alert" className="text-label text-neg">
              {create.error instanceof ApiError ? create.error.message : "The watchlist wasn't made. Try again."}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <Button onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" variant="primary" disabled={!name.trim() || create.isPending}>
              Create watchlist
            </Button>
          </div>
        </form>
      </Dialog>
    </>
  );
}

/**
 * Saved screens and watchlists (HANDOFF.md §5): each screen with what changed since the last
 * build, and one screen's run history as markers along a dashed trail. The API runs every saved
 * screen on the current build when the list is read; nothing here calls a model.
 */
export function SavedPage() {
  const screensQ = useSavedScreens();
  const listsQ = useWatchlists();
  const metrics = useMetrics();
  const defs = useMemo<Defs>(() => metricMap((metrics.data?.metrics ?? []) as MetricDefinition[]), [metrics.data]);
  const screens = useMemo(() => screensQ.data?.screens ?? [], [screensQ.data]);
  const lists = useMemo(() => listsQ.data?.watchlists ?? [], [listsQ.data]);
  const [picked, setPicked] = useState<Selected | null>(null);
  // What is open: the pick if it still exists, else the first screen, else the first watchlist.
  const selected: Selected | null = useMemo(() => {
    if (picked && (picked.kind === "screen" ? screens : lists).some((x) => x.id === picked.id)) return picked;
    if (screens[0]) return { kind: "screen", id: screens[0].id };
    return lists[0] ? { kind: "watchlist", id: lists[0].id } : null;
  }, [picked, screens, lists]);
  const screen = selected?.kind === "screen" ? screens.find((s) => s.id === selected.id) : undefined;
  const list = selected?.kind === "watchlist" ? lists.find((w) => w.id === selected.id) : undefined;
  const is = (kind: Selected["kind"], id: string) => (selected?.kind === kind && selected.id === id ? "true" : undefined);
  const pick = (kind: Selected["kind"], id: string, label: string) => {
    setPicked({ kind, id });
    recordOpened(kind === "screen" ? "Saved screen" : "Watchlist", label, "/saved");
  };
  const loading = !screensQ.data || !listsQ.data;
  // The open screen or watchlist is the page's primary card: the one box the sky points at. No rail outside Home.
  const panel = useRef<HTMLDivElement>(null);
  useSkyFocus(panel, { rail: false, disabled: loading || !selected || Boolean(screensQ.error || listsQ.error) });
  useSkyOpen(); // the lists and the open panel are cards; nothing else carries a figure

  return (
    <main>
      <PageHeader
        photo="saved"
        crumb={
          <Link href="/library" className="underline underline-offset-2">
            Library
          </Link>
        }
        title="Saved screens"
        lead="Each screen reruns on every build and shows who joined and who dropped out."
      />
      <div className="mx-auto w-full max-w-290 px-4 pb-16 sm:px-10">
        {screensQ.error || listsQ.error ? (
          <ErrorState source="Your saved screens and watchlists" onRetry={() => void Promise.all([screensQ.refetch(), listsQ.refetch()])} />
        ) : loading ? (
          <div role="status" aria-label="Loading saved screens" className="space-y-3">
            <Skeleton shape="block" className="h-64" />
          </div>
        ) : (
          <div className="grid gap-10 lg:grid-cols-2">
            <div className="min-w-0">
              <section aria-labelledby="saved-screens-h">
                <div className="mb-2 flex items-center justify-between gap-3">
                  <h2 id="saved-screens-h" className="font-display text-title font-medium text-ink">
                    Screens
                  </h2>
                  <Link href="/screener" className="inline-flex h-ctl items-center rounded-control border border-line-strong px-3 text-label text-ink hover:bg-dune/50">
                    New screen
                  </Link>
                </div>
                {screens.length === 0 ? (
                  <EmptyState title="No saved screens yet">Build a screen in the screener and choose Save. It will run again on every new build.</EmptyState>
                ) : (
                  <ul aria-label="Saved screens" className={LIST_CARD}>
                    {screens.map((s) => (
                      <li key={s.id}>
                        <button type="button" aria-current={is("screen", s.id)} onClick={() => pick("screen", s.id, s.name)} className={ROW}>
                          <span className="flex justify-between gap-3">
                            <span className="font-semibold text-ink">{s.name}</span>
                            <span className="num font-semibold text-ink">{s.last_run ? formatCount(s.last_run.total) : "not run"}</span>
                          </span>
                          <span className="mt-1 flex flex-wrap justify-between gap-x-3 text-meta text-ink-soft">
                            <span className="min-w-0 flex-1 truncate">{filterLine(s.screen as Screen, defs)}</span>
                            <ChangeBadge id={s.id} />
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
                <Portability count={screens.length} />
              </section>
              <section aria-labelledby="saved-lists-h" className="mt-9">
                <div className="mb-2 flex items-center justify-between gap-3">
                  <h2 id="saved-lists-h" className="font-display text-title font-medium text-ink">
                    Watchlists
                  </h2>
                  <NewWatchlist onCreated={(id) => setPicked({ kind: "watchlist", id })} />
                </div>
                {lists.length === 0 ? (
                  <EmptyState title="No watchlists yet">Make a list, then add companies to it by ticker.</EmptyState>
                ) : (
                  <ul aria-label="Watchlists" className={LIST_CARD}>
                    {lists.map((w) => (
                      <li key={w.id}>
                        <button type="button" aria-current={is("watchlist", w.id)} onClick={() => pick("watchlist", w.id, w.name)} className={ROW}>
                          <span className="flex justify-between gap-3">
                            <span className="font-semibold text-ink">{w.name}</span>
                            <span className="num font-semibold text-ink">{formatCount(w.items.length)}</span>
                          </span>
                          <span className="mt-1 block text-meta text-ink-soft">{w.items.length === 0 ? "Empty" : `${w.items.length === 1 ? "1 company" : `${formatCount(w.items.length)} companies`}`}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
            <div ref={panel} className="min-w-0">
              {screen ? <ScreenTrail key={screen.id} screen={screen} defs={defs} onDeleted={() => setPicked(null)} /> : list ? <WatchlistPanel key={list.id} list={list} onDeleted={() => setPicked(null)} /> : <p className="text-label text-ink-soft">Nothing saved yet.</p>}
            </div>
          </div>
        )}
      </div>
    </main>
  );
}
