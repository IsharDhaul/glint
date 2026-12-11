"use client";

import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { type ReactNode, type RefObject, useId, useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { useReducedMotion } from "@/components/ui/motion";
import { DateText, Id } from "@/components/ui/Type";
import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "@/lib/api/client";
import { queryKeys, useUsage } from "@/lib/api/hooks";
import { formatCount, formatDate, formatUsd } from "@/lib/format";
import { costView } from "@/lib/generate";
import { type ChatAction, EFFORT_LABEL, type Excerpt, type Figure, groundingReasons, type Item, linkFigures, modelLabel, type Options, PLAIN_TITLE, type Reply, type Step, stepLine, workingText } from "@/lib/nebula/chat";
import { useFreePath } from "@/lib/nebula/free";
import { CURVE, DURATION } from "@/lib/motion/tokens";

// The thread (WT-72 step 6, DUNE.md D9): a session, as the agent room is. Your message in the
// "You" bubble; Nebula's steps as they finish, each opening to the figures its tool printed; then
// the answer, whole and checked (CHAT.md C1), on a card, since a figure never sits on the sky.

const TICK = { duration: DURATION.slow / 1000, ease: CURVE.enter };
const LAND = { duration: DURATION.base / 1000, ease: CURVE.enter };

/** "A choice, not a fact" (principle 10): Nebula's own assumptions and filters, and figures that rest on them. */
export function ChoiceBadge() {
  return <span className="ml-2 inline-flex rounded-control bg-caution-wash px-1.5 py-px text-meta whitespace-nowrap text-caution">A choice, not a fact</span>;
}

const BASIS: Record<string, string> = { ttm: "TTM", mrq: "MRQ", fy: "FY", q: "quarter", daily: "daily", mixed: "mixed basis", build: "build" };
const SOURCE: Record<Figure["source"], string> = {
  metric: "a metric from the build",
  line_item: "a line of the filed financials",
  price: "a market price (tier 2), not a filing",
  valuation: "computed by Glint from filed figures and the price, on assumptions",
  screen: "a screen run on the build",
  fund: "the paper fund’s own record",
  build: "the build’s own facts",
};

/** One figure, down to where it came from: its basis and period, the XBRL tag and the filing. */
export function FigureLine({ f, anchor }: { f: Figure; anchor?: string }) {
  const where = [f.basis ? BASIS[f.basis] ?? f.basis : null, f.period_end ? `period ending ${formatDate(f.period_end)}` : null].filter(Boolean).join(", ");
  return (
    <li id={anchor} tabIndex={anchor ? -1 : undefined} data-figure={f.id} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 rounded-control py-1.5 outline-none focus-visible:ring-2 focus-visible:ring-hand target:bg-dune/60">
      <span className="text-label text-ink-soft">
        {f.label}
        {f.choice && <ChoiceBadge />}
      </span>
      <span className="num text-label font-semibold text-ink" title={f.note?.message}>
        {f.text}
      </span>
      <span className="col-span-2 text-meta text-muted">
        {SOURCE[f.source]}
        {where && `; ${where}`}
        {f.tag && (
          <>
            ; tag <Id>{f.tag}</Id>
          </>
        )}
        {f.accession && (
          <>
            ; accession <Id>{f.accession}</Id>
          </>
        )}
        {f.note && f.text !== "—" && f.text !== "n/m" ? `; ${f.note.message}` : null}
        {(f.text === "—" || f.text === "n/m") && f.note ? `; ${f.note.message}` : null}
        {f.ticker && (f.accession || f.source === "metric" || f.source === "line_item") && (
          <>
            {" "}
            <Link href={`/research/${encodeURIComponent(f.ticker)}`} className="text-brand underline underline-offset-2">
              {f.ticker}’s sources
            </Link>
          </>
        )}
      </span>
    </li>
  );
}

function ExcerptLine({ e, anchor }: { e: Excerpt; anchor?: string }) {
  return (
    <li id={anchor} tabIndex={anchor ? -1 : undefined} data-excerpt={e.id} className="rounded-control py-1.5 outline-none focus-visible:ring-2 focus-visible:ring-hand">
      <blockquote className="border-l-2 border-line-strong pl-3 text-label text-ink-soft">“{e.text}”</blockquote>
      <p className="mt-1 text-meta text-muted">
        {e.ticker}, {e.document}
        {e.section ? `, ${e.section}` : ""}; accession <Id>{e.accession}</Id>, characters <span className="num">{formatCount(e.start)}</span> to <span className="num">{formatCount(e.end)}</span>.{" "}
        <Link href={`/research/${encodeURIComponent(e.ticker)}/filing`} className="text-brand underline underline-offset-2">
          Read it in the filing
        </Link>
      </p>
    </li>
  );
}

/** One step, one line; opening it shows what the tool printed (brief step 6). */
function StepRow({ step, open, onToggle, rowKey }: { step: Step; open: boolean; onToggle: () => void; rowKey: string }) {
  const id = useId();
  const r = step.result;
  const has = !!r && (r.figures.length > 0 || r.excerpts.length > 0 || !r.ok);
  return (
    <div data-step-row={rowKey} data-done={r ? "true" : "false"} className="border-t border-line first:border-t-0">
      <button type="button" aria-expanded={has ? open : undefined} aria-controls={has ? id : undefined} disabled={!has} onClick={onToggle} className="flex w-full items-center gap-2 py-1.5 text-left text-label text-ink-soft enabled:hover:text-ink disabled:cursor-default">
        {r ? <Icon name={has && open ? "chevron-down" : "chevron-right"} className={`shrink-0 ${has ? "text-muted" : "text-transparent"}`} /> : <span aria-hidden className="mx-[3px] size-2 shrink-0 animate-pulse rounded-full bg-brand motion-reduce:animate-none" />}
        <span className={`min-w-0 truncate ${r && !r.ok ? "text-caution" : ""}`}>{stepLine(step)}</span>
      </button>
      {has && (
        <div id={id} hidden={!open} className="pb-3 pl-6">
          {!r.ok && <p className="text-meta text-muted">{r.error ?? "The tool had nothing to show."}</p>}
          {r.figures.length > 0 && (
            <ul aria-label={`Figures: ${stepLine(step)}`} className="mt-1 divide-y divide-line">
              {r.figures.map((f) => (
                <FigureLine key={f.id} f={f} />
              ))}
            </ul>
          )}
          {r.excerpts.length > 0 && (
            <ul aria-label={`Excerpts: ${stepLine(step)}`} className="mt-1 space-y-2">
              {r.excerpts.map((e) => (
                <ExcerptLine key={e.id} e={e} />
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

/** The model, effort, cost and build under every reply (CHAT.md C4). */
function ReplyFooter({ end, options }: { end: Item; options: Options | undefined }) {
  const bits: ReactNode[] = [];
  if (end.model) bits.push(<span key="m">{modelLabel(options, end.model)}</span>);
  if (end.effort) bits.push(<span key="e">{EFFORT_LABEL[end.effort]} effort</span>);
  if (typeof end.cost_usd === "number")
    bits.push(
      <span key="c">
        cost <span className="num">{formatUsd(end.cost_usd)}</span>
      </span>,
    );
  if (end.build_id)
    bits.push(
      <span key="b">
        build <Id>{end.build_id}</Id>
      </span>,
    );
  return (
    <p data-reply-footer className="mt-3 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 border-t border-line pt-2.5 text-meta text-muted">
      {bits.map((b, i) => (
        <span key={i} className="inline-flex items-center gap-1.5">
          {i > 0 && <span aria-hidden>·</span>}
          {b}
        </span>
      ))}
      <span aria-hidden>·</span>
      <DateText iso={end.created_at}>{formatDate(end.created_at)}</DateText>
    </p>
  );
}

/** What a card that can spend would cost, from the meter's own figures (as Home's bar says it). */
function ActionCost({ a }: { a: ChatAction }) {
  const usage = useUsage();
  const ticker = a.kind === "generate_report" ? (a.ticker ?? "") : "";
  // The stored report says how many sections a written one has (a call each). Reading it costs nothing.
  const research = useQuery({
    queryKey: queryKeys.research(ticker),
    queryFn: () => unwrap(api.GET("/api/research/{ticker}", { params: { path: { ticker } } })),
    enabled: ticker !== "",
    staleTime: Infinity,
    retry: false,
  });
  const u = usage.data;
  if (!a.costs || !u) return null;
  if (!u.model_available) return <>No model key is set, so nothing there can use one.</>;
  if (a.kind !== "generate_report") return <>Starting a debate there runs Nebula’s agents; a run stops at {formatUsd(u.run_budget_usd)}.</>;
  const sections = ticker ? (research.data?.report?.sections.length ?? null) : null;
  const c = costView(u, sections);
  if (c.estimate !== null)
    return (
      <>
        Writing it costs about <span className="num text-ink">{formatUsd(c.estimate)}</span> ({formatCount(sections ?? 0)} sections at your average this month).
      </>
    );
  return <>Writing it asks a model; a run stops at {formatUsd(c.runCap)}.</>;
}

function ActionCards({ actions }: { actions: readonly ChatAction[] }) {
  if (actions.length === 0) return null;
  return (
    <ul aria-label="Next steps" className="mt-4 grid gap-2 sm:grid-cols-2">
      {actions.map((a) => (
        <li key={`${a.kind}-${a.href}`}>
          <Link href={a.href} data-action={a.kind} className="flex h-full flex-col rounded-panel bg-raised px-3.5 py-2.5 ring-1 ring-line transition-colors duration-150 hover:ring-line-strong focus-visible:ring-2 focus-visible:ring-hand">
            <span className="flex items-center gap-2 text-label font-semibold text-ink">
              {a.label}
              <Icon name="chevron-right" className="ml-auto text-muted" />
            </span>
            <span className="mt-0.5 text-meta text-muted">{a.costs ? <ActionCost a={a} /> : "Opening it costs nothing."}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

/** The answer: the prose with its cited figures linked to their source below, then what Nebula
 * chose, what it doesn't know, the questions it raises and the next steps as cards. */
function AnswerCard({ end, replyKey, figures, excerpts, options, cardRef }: { end: Item; replyKey: string; figures: Map<string, Figure>; excerpts: Map<string, Excerpt>; options: Options | undefined; cardRef?: RefObject<HTMLElement | null> }) {
  const a = end.answer!;
  const citedFigures = a.cites.flatMap((id) => (figures.has(id) ? [figures.get(id)!] : []));
  const citedExcerpts = a.cites.flatMap((id) => (excerpts.has(id) ? [excerpts.get(id)!] : []));
  const anchor = (id: string) => `src-${replyKey}-${id}`;
  const paragraphs = a.text.split(/\n{2,}/);
  return (
    <section ref={cardRef} aria-label="Nebula’s answer" data-answer className="rounded-panel bg-paper-sky px-4 py-4 shadow-card ring-1 ring-line sm:px-5">
      <div className="space-y-3 text-report text-ink-soft">
        {paragraphs.map((p, i) => (
          <p key={i}>
            {linkFigures(p, citedFigures).map((s, j) =>
              s.figure ? (
                <a key={j} href={`#${anchor(s.figure.id)}`} data-cite={s.figure.id} title={`${s.figure.label}: where it comes from`} className="num font-semibold text-ink underline decoration-brand-soft/70 decoration-dotted underline-offset-4 hover:decoration-solid">
                  {s.text}
                </a>
              ) : (
                <span key={j}>{s.text}</span>
              ),
            )}
          </p>
        ))}
      </div>
      {a.choices.length > 0 && (
        <div className="mt-4">
          <h4 className="text-label font-semibold text-ink">
            Nebula’s choices
            <ChoiceBadge />
          </h4>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-label text-ink-soft">
            {a.choices.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
        </div>
      )}
      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <div>
          <h4 className="text-label font-semibold text-ink">What I don’t know</h4>
          {a.unknowns.length ? (
            <ul className="mt-1 list-disc space-y-1 pl-5 text-label text-ink-soft">
              {a.unknowns.map((u) => (
                <li key={u}>{u}</li>
              ))}
            </ul>
          ) : (
            <p className="mt-1 text-label text-muted">Nebula listed nothing.</p>
          )}
        </div>
        <div>
          <h4 className="text-label font-semibold text-ink">Questions this raises</h4>
          {a.questions.length ? (
            <ul className="mt-1 list-disc space-y-1 pl-5 text-label text-ink-soft">
              {a.questions.map((q) => (
                <li key={q}>{q}</li>
              ))}
            </ul>
          ) : (
            <p className="mt-1 text-label text-muted">Nebula listed none.</p>
          )}
        </div>
      </div>
      {(citedFigures.length > 0 || citedExcerpts.length > 0) && (
        <div className="mt-4 rounded-panel bg-well px-3.5 py-2 ring-1 ring-line">
          <h4 className="text-label font-semibold text-ink">Sources</h4>
          {citedFigures.length > 0 && (
            <ul aria-label="Cited figures" className="divide-y divide-line">
              {citedFigures.map((f) => (
                <FigureLine key={f.id} f={f} anchor={anchor(f.id)} />
              ))}
            </ul>
          )}
          {citedExcerpts.length > 0 && (
            <ul aria-label="Cited excerpts" className="mt-1 space-y-2">
              {citedExcerpts.map((e) => (
                <ExcerptLine key={e.id} e={e} anchor={anchor(e.id)} />
              ))}
            </ul>
          )}
        </div>
      )}
      <ActionCards actions={a.actions} />
      <ReplyFooter end={end} options={options} />
    </section>
  );
}

/** A reply with no answer: the reason in a sentence, what was read, and the free path (step 8). Never empty. */
function PlainCard({ end, steps, question, options }: { end: Item; steps: readonly Step[]; question: string; options: Options | undefined }) {
  const p = end.plain!;
  const free = useFreePath(question);
  const read = steps.filter((s) => s.result?.ok);
  const reasons = groundingReasons(p);
  return (
    <section role="note" aria-label="No answer" data-plain={p.reason} className="rounded-panel bg-paper-sky px-4 py-4 shadow-card ring-1 ring-line sm:px-5">
      <h4 className="flex items-center gap-2 text-section font-semibold text-ink">
        <Icon name="info" className="text-muted" />
        {PLAIN_TITLE[p.reason]}
      </h4>
      <p className="mt-1.5 text-report text-ink-soft">{p.message}</p>
      {reasons.length > 0 && (
        <ul className="mt-2 list-disc space-y-0.5 pl-5 text-label text-ink-soft">
          {reasons.map((r, i) => (
            <li key={i}>{r}</li>
          ))}
        </ul>
      )}
      <p className="mt-3 text-label text-ink-soft">
        {read.length > 0 ? (
          <>
            What Nebula read is in the {read.length === 1 ? "step" : `${formatCount(read.length)} steps`} above; each opens to its figures and their sources.
          </>
        ) : (
          "Nebula read nothing before it stopped, so there is nothing to show from the tools."
        )}
      </p>
      <p data-free-path className="mt-2 text-label text-ink-soft">
        {free ? (
          <>
            With no model:{" "}
            <Link href={free.href} className="text-brand underline underline-offset-2">
              {free.link}
            </Link>
            . It costs nothing.
          </>
        ) : (
          <>
            With no model, the screener, the research reports and the agent room still open:{" "}
            <Link href="/screener" className="text-brand underline underline-offset-2">
              open the screener
            </Link>
            .
          </>
        )}
      </p>
      <ReplyFooter end={end} options={options} />
    </section>
  );
}

/** "You": what you asked, as you typed it. */
function YouBubble({ text, at }: { text: string; at: string }) {
  return (
    <div data-you className="ml-auto w-fit max-w-[85%] rounded-panel bg-raised px-4 py-2.5 ring-1 ring-line">
      <p className="flex items-baseline gap-2 text-meta text-muted">
        <span className="font-semibold text-ink-soft">You</span>
        <DateText iso={at}>{formatDate(at)}</DateText>
      </p>
      <p className="mt-0.5 text-prose whitespace-pre-wrap text-ink">{text}</p>
    </div>
  );
}

/** One reply: the question, Nebula's steps as they arrive, then its end. The steps and the end are
 * live regions, so a screen reader hears each step and the answer once, as they arrive. */
export function ReplyView({ reply, figures, excerpts, options, isOpen, toggle, live, answerRef }: { reply: Reply; figures: Map<string, Figure>; excerpts: Map<string, Excerpt>; options: Options | undefined; isOpen: (k: string) => boolean; toggle: (k: string) => void; live: boolean; answerRef?: RefObject<HTMLElement | null> }) {
  const still = useReducedMotion();
  const end = reply.end;
  return (
    <li data-reply={reply.turnId} className="space-y-3">
      {reply.user && <YouBubble text={reply.user.text} at={reply.user.at} />}
      <div className="flex items-baseline gap-2.5">
        <Icon name="spark" weight={600} className="translate-y-0.5 text-section text-brand" />
        <span className="text-prose font-semibold text-ink">Nebula</span>
      </div>
      <div className="space-y-3 pl-7">
        {(reply.steps.length > 0 || live) && (
          <div role="group" aria-label="Nebula’s steps" className="rounded-panel bg-well/70 px-3 py-0.5 ring-1 ring-line empty:hidden">
            <ol aria-live="polite" aria-relevant="additions">
              <AnimatePresence initial={false}>
                {reply.steps.map((s) => {
                  const k = `${reply.turnId}-${s.call.call_id}`;
                  return (
                    <motion.li key={k} initial={still ? false : { opacity: 0 }} animate={{ opacity: 1 }} transition={TICK}>
                      <StepRow step={s} rowKey={k} open={isOpen(k)} onToggle={() => toggle(k)} />
                    </motion.li>
                  );
                })}
              </AnimatePresence>
            </ol>
            {reply.steps.length === 0 && <p className="py-1.5 text-label text-muted">No step yet.</p>}
          </div>
        )}
        {!end && (
          <p data-working className="flex h-6 items-center gap-2 text-label text-ink-soft">
            <span aria-hidden className="size-1.5 shrink-0 animate-pulse rounded-full bg-brand motion-reduce:animate-none" />
            <span className="min-w-0 truncate">{workingText(reply)}</span>
          </p>
        )}
        <div aria-live="polite" aria-relevant="additions">
          <AnimatePresence initial={false}>
            {end && (
              <motion.div key="end" initial={still ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={LAND}>
                {end.answer ? <AnswerCard end={end} replyKey={reply.turnId} figures={figures} excerpts={excerpts} options={options} cardRef={answerRef} /> : <PlainCard end={end} steps={reply.steps} question={reply.user?.text ?? ""} options={options} />}
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>
    </li>
  );
}

/** Which step rows are open: all closed to start. */
export function useOpenRows() {
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  return {
    isOpen: (k: string) => open.has(k),
    toggle: (k: string) => setOpen((o) => (o.has(k) ? new Set([...o].filter((x) => x !== k)) : new Set([...o, k]))),
  };
}
