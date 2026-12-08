"use client";

import Link from "next/link";
import { useId, useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { Provenance } from "@/components/ui/Provenance";
import { Skeleton } from "@/components/ui/Skeleton";
import { Slider } from "@/components/ui/Slider";
import { ErrorState } from "@/components/ui/States";
import { notify } from "@/components/ui/Toast";
import { DateText, Id } from "@/components/ui/Type";
import { ApiError } from "@/lib/api/client";
import { useDecide } from "@/lib/api/hooks";
import { formatDateTimeEt, formatFrac } from "@/lib/format";
import {
  type Check,
  citedText,
  type Debate,
  OUTCOME_LABEL,
  parseTrigger,
  type Role,
  ROLE_LABEL,
  stageLabel,
  STATUS_LABEL,
  terms,
  timeline,
  triggerText,
  type Turn,
  turnHeadline,
  turnView,
} from "@/lib/room";
import { useLiveDebate } from "./stream";

const TONE: Record<Role, string> = {
  analyst: "bg-agent-analyst",
  risk: "bg-agent-risk",
  pm: "bg-agent-pm",
};
const EDGE: Record<Role, string> = {
  analyst: "border-l-agent-analyst",
  risk: "border-l-agent-risk",
  pm: "border-l-agent-pm",
};

/**
 * One agent's turn. Turns reach the page only after they pass grounding; a withheld one says so.
 * The argument reads down the left; on a wide screen the turn's choices and sources sit beside
 * it (WT-54: the live debate's paragraphs left half the card empty).
 */
function TurnCard({ turn, nth }: { turn: Turn; nth: number }) {
  const id = useId();
  const v = turnView(turn);
  const withheld = turn.withheld || !turn.output;
  const choices =
    v.conviction !== null || v.reviewDays !== null || v.triggers.length > 0;
  return (
    <article
      aria-labelledby={id}
      data-turn={turn.agent}
      className={`rounded-panel border border-l-4 border-line bg-paper p-5 shadow-card lg:grid lg:grid-cols-[minmax(0,1fr)_15rem] lg:gap-x-10 ${EDGE[turn.agent]}`}
    >
      <div className="min-w-0">
        <header className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <p className="flex items-center gap-2 text-label font-semibold text-ink">
            <span
              aria-hidden
              className={`size-2.5 rounded-full ${TONE[turn.agent]}`}
            />
            {ROLE_LABEL[turn.agent]}
          </p>
          <h3 id={id} className="font-display text-title font-medium text-ink">
            {turnHeadline(turn, nth)}
          </h3>
        </header>
        {withheld ? (
          <p className="mt-3 text-label text-ink-soft">
            This turn didn&apos;t pass its checks twice, so its text is
            withheld. Nothing it said reached the decision.
          </p>
        ) : (
          <div className="mt-3 space-y-4">
            {v.prose && (
              <p className="max-w-165 font-display text-report text-ink-soft">
                {v.prose}
              </p>
            )}
            {v.variantView && (
              <div className="max-w-165">
                <p className="text-label font-semibold text-ink">
                  Where it differs from the market
                </p>
                <p className="mt-1 text-prose text-ink-soft">{v.variantView}</p>
              </div>
            )}
            {v.concerns.length > 0 && (
              <div className="max-w-165">
                <p className="text-label font-semibold text-ink">Concerns</p>
                <ul className="mt-1 list-disc space-y-1.5 pl-5 text-prose text-ink-soft">
                  {v.concerns.map((c) => (
                    <li key={c}>{c}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>
      <aside
        aria-label={`${ROLE_LABEL[turn.agent]}'s choices and sources`}
        className="mt-4 space-y-3 border-t border-line pt-3 text-meta text-ink-soft lg:mt-1 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-6"
      >
        {!withheld && choices && (
          <ul className="flex flex-wrap gap-x-6 gap-y-1 lg:flex-col">
            {v.conviction !== null && (
              <li>
                Conviction{" "}
                <span className="num text-ink">{formatFrac(v.conviction)}</span>{" "}
                (its choice)
              </li>
            )}
            {v.reviewDays !== null && (
              <li>
                Review in <span className="num text-ink">{v.reviewDays}</span>{" "}
                days
              </li>
            )}
            {v.triggers.map((t) => (
              <li key={t.kind}>{triggerText(t)}</li>
            ))}
          </ul>
        )}
        {!withheld && v.cited.length > 0 && (
          <details className="text-muted">
            <summary className="cursor-pointer text-ink-soft">
              {citedText(v.cited.length)}
            </summary>
            <ul className="mt-2 flex flex-wrap gap-1.5">
              {v.cited.map((c) => (
                <li key={c}>
                  <Id>{c}</Id>
                </li>
              ))}
            </ul>
          </details>
        )}
        <p className="inline-flex items-center gap-1">
          <Icon name={turn.grounded ? "check" : "warning"} />
          {turn.grounded ? "Every number traced to its source" : "Not grounded"}
        </p>
        <p className="text-muted">
          <Id>{turn.model}</Id>, prompt <Id>{turn.prompt_version}</Id>
        </p>
      </aside>
    </article>
  );
}

/** The gate between turns: code checks the mandate, and no agent can argue with it (principle 11). */
function CheckLine({ check }: { check: Check }) {
  const failed = check.results.filter((r) => !r.passed);
  return (
    <div
      data-check={check.stage}
      className="rounded-panel border border-dashed border-line-strong bg-well px-5 py-3"
    >
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-label text-ink">
        <Icon
          name={check.passed ? "check" : "warning"}
          className={check.passed ? "" : "text-neg"}
        />
        <span>
          <span className="font-semibold">
            Mandate check on {stageLabel(check)}:
          </span>{" "}
          {check.passed
            ? "every limit passes."
            : `${failed.length === 1 ? "one limit fails" : `${failed.length} limits fail`}, so the size is cut.`}
        </span>
        <span className="text-ink-soft">
          Largest size every limit allows:{" "}
          <span className="num text-ink">{formatFrac(check.max_size)}</span>.
        </span>
      </p>
      <details className="mt-1 text-meta text-ink-soft">
        <summary className="cursor-pointer">
          The {check.results.length} limits, mandate version{" "}
          <span className="num">{check.mandate_version}</span>
        </summary>
        <ul className="mt-2 space-y-1">
          {check.results.map((r) => (
            <li key={r.limit} className="flex items-baseline gap-2">
              <Icon
                name={r.passed ? "check" : "warning"}
                className={r.passed ? "text-muted" : "text-neg"}
              />
              <span className={r.passed ? "" : "font-semibold text-ink"}>
                {r.passed ? "" : "Fails: "}
                {r.sentence}
              </span>
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

/** When an approved paper order fills (the broker's rule: never at a close before the decision). */
const FILL_RULE =
  "It fills at the close of the first trading session after today, on paper.";

/**
 * Your decision, pinned to the bottom of the page. On a phone it is one row (approve, reject and a
 * button for the size and the reason) so it doesn't cover the debate (WT-54: at full height it
 * took a third of the screen).
 */
function DecisionBar({ debate }: { debate: Debate }) {
  const { pmSize, checked } = terms(debate);
  const decide = useDecide(debate.id);
  const [size, setSize] = useState(pmSize ?? checked ?? 0);
  const [reason, setReason] = useState("");
  const [options, setOptions] = useState(false);
  const reasonId = useId();
  const optionsId = useId();
  if (checked === null || checked <= 0) return null;
  const step = 0.0025;
  const min = step;
  const send = (outcome: "approve" | "reject") =>
    decide.mutate(
      {
        outcome,
        size: outcome === "approve" ? size : null,
        reason: reason.trim() || null,
      },
      {
        onSuccess: (res) => {
          const d = res.debate.decision;
          notify(d ? OUTCOME_LABEL[d.outcome] : "Decision recorded", {
            description:
              d?.outcome === "reject"
                ? "Nothing was ordered."
                : `${debate.ticker} at ${d?.size != null ? formatFrac(d.size) : "the checked size"} of the fund. ${FILL_RULE}`,
          });
        },
      },
    );
  const error =
    decide.error instanceof ApiError
      ? decide.error.message
      : decide.error
        ? "The decision didn't go through. Nothing was ordered."
        : null;
  return (
    <section
      aria-label="Your decision"
      className="sticky bottom-0 z-10 border-t border-line bg-ground/95 px-4 py-4 backdrop-blur-sm sm:px-6"
    >
      <div className="mx-auto grid w-full max-w-290 items-end gap-x-8 gap-y-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] lg:gap-y-4">
        <div id={optionsId} className={options ? "" : "hidden lg:block"}>
          <div className="flex items-baseline justify-between gap-3 text-label">
            <span className="text-ink">Size, as a share of the fund</span>
            <span className="num font-semibold text-ink">
              {formatFrac(size)}
            </span>
          </div>
          <Slider
            label="Size, as a share of the fund"
            value={size}
            min={min}
            max={checked}
            step={step}
            onChange={setSize}
            valueText={formatFrac(size)}
            disabled={decide.isPending}
            className="mt-1"
          />
          <p className="mt-1 text-meta text-muted">
            Up to the checked size, {formatFrac(checked)}.
            {pmSize !== null && (
              <> The portfolio manager chose {formatFrac(pmSize)}.</>
            )}{" "}
            The mandate is checked again when you decide.
          </p>
        </div>
        <div className={options ? "" : "hidden lg:block"}>
          <label htmlFor={reasonId} className="text-label text-ink">
            Your reason (kept in the ledger)
          </label>
          <input
            id={reasonId}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            maxLength={280}
            disabled={decide.isPending}
            placeholder="Optional"
            className="mt-1 h-10 w-full rounded-control border border-line-strong bg-well px-3 text-label text-ink placeholder:text-muted"
          />
        </div>
        <div className="flex flex-wrap gap-2.5">
          <button
            type="button"
            disabled={decide.isPending}
            onClick={() => send("approve")}
            className="inline-flex h-10 items-center rounded-control bg-brand px-4 text-prose font-semibold text-on-brand transition-colors duration-150 ease-out hover:bg-brand/90 disabled:opacity-60"
          >
            {decide.isPending ? "Sending…" : `Approve at ${formatFrac(size)}`}
          </button>
          <button
            type="button"
            disabled={decide.isPending}
            onClick={() => send("reject")}
            className="inline-flex h-10 items-center rounded-control border border-line-strong bg-paper px-4 text-prose text-ink transition-colors duration-150 ease-out hover:border-ink-soft disabled:opacity-60"
          >
            Reject
          </button>
          <button
            type="button"
            aria-expanded={options}
            aria-controls={optionsId}
            onClick={() => setOptions((o) => !o)}
            className="inline-flex h-10 items-center px-1 text-label text-ink-soft underline underline-offset-2 lg:hidden"
          >
            {options ? "Hide size and reason" : "Size and reason"}
          </button>
        </div>
      </div>
      <p className="mx-auto mt-2 w-full max-w-290 text-meta text-muted">
        {FILL_RULE}
      </p>
      {error && (
        <p
          role="alert"
          className="mx-auto mt-3 w-full max-w-290 text-label font-semibold text-neg"
        >
          {error}
        </p>
      )}
    </section>
  );
}

function Decided({ debate }: { debate: Debate }) {
  const d = debate.decision;
  if (!d) return null;
  return (
    <section
      aria-label="The decision"
      className="rounded-panel border border-line-strong bg-raised p-5 shadow-card"
    >
      <h2 className="font-display text-headline font-medium text-ink">
        {OUTCOME_LABEL[d.outcome]}
        {d.size !== null && d.outcome !== "reject" && (
          <>
            {" "}
            at <span className="num">{formatFrac(d.size)}</span>
          </>
        )}
      </h2>
      <p className="mt-2 text-label text-ink-soft">
        {d.mode === "human"
          ? "Decided by you"
          : "Decided by the portfolio manager, inside the mandate"}
        ,{" "}
        <DateText iso={d.created_at}>{formatDateTimeEt(d.created_at)}</DateText>
        .{" "}
        {d.outcome === "reject" ? (
          "Nothing was ordered."
        ) : (
          <>
            The order is on paper. It fills at the close of the first trading
            session after the decision, never at an earlier close;{" "}
            <Link href="/fund" className="text-brand underline underline-offset-2">
              your fund
            </Link>{" "}
            shows it once it has.
          </>
        )}
      </p>
      {d.reason && (
        <p className="mt-2 max-w-165 text-label text-ink">Reason: {d.reason}</p>
      )}
      {d.exit_triggers.length > 0 && (
        <ul className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-meta text-ink-soft">
          {d.exit_triggers.map((t) => (
            <li key={t}>{triggerText(parseTrigger(t))}</li>
          ))}
        </ul>
      )}
    </section>
  );
}

/**
 * One debate (HANDOFF.md §5, mushrooms on dark bark): the analyst, the risk manager and the
 * portfolio manager in their three colours, a mandate check between turns, and your decision.
 * The prose is a model's, written over sourced figures, so the page is labelled Illustrative;
 * the sizes, limits and checks are code. Paper money only.
 */
export function DebateView({ id }: { id: string }) {
  const q = useLiveDebate(id);
  const debate = q.data?.debate;
  const missing = q.error instanceof ApiError && q.error.status === 404;
  const p = debate?.proposal;
  return (
    <main className="flex min-h-[calc(100dvh-var(--banner-h)-var(--header-h))] flex-col">
      <PageHeader
        compact
        photo="room-mushrooms"
        crumb={
          <>
            <Link href="/fund/room" className="underline underline-offset-2">
              Agent room
            </Link>
            <Provenance
              kind="illustrative"
              detail="written by a model over sourced figures; sizes and limits are code"
            />
            {p?.report_id && (
              <Provenance
                kind="real"
                detail={
                  <>
                    figures from research report{" "}
                    <Id>{p.report_id.slice(0, 8)}</Id>
                  </>
                }
              />
            )}
          </>
        }
        title={
          debate && p
            ? `${p.action === "buy" || p.action === "add" ? "Buy" : "Sell"} ${debate.ticker}?`
            : missing
              ? "No such debate"
              : "Loading the debate…"
        }
        lead={
          debate ? (
            <>
              {STATUS_LABEL[debate.status]}. Opened{" "}
              <DateText iso={debate.created_at}>
                {formatDateTimeEt(debate.created_at)}
              </DateText>
              . Paper money only.
            </>
          ) : undefined
        }
        actions={
          debate && (
            <>
              <Link
                href={`/screener/${encodeURIComponent(debate.ticker)}`}
                className="inline-flex h-ctl items-center rounded-control border border-line-strong bg-paper px-3 text-label text-ink-soft hover:border-ink-soft"
              >
                {debate.ticker} detail
              </Link>
              <Link
                href={`/research/${encodeURIComponent(debate.ticker)}`}
                className="inline-flex h-ctl items-center rounded-control border border-line-strong bg-paper px-3 text-label text-ink-soft hover:border-ink-soft"
              >
                Research report
              </Link>
            </>
          )
        }
      />
      <div className="mx-auto w-full max-w-290 flex-1 space-y-4 px-4 pb-10 sm:px-6">
        {q.error ? (
          <>
            <ErrorState
              source="This debate"
              detail={
                missing ? (
                  <>
                    There is no debate with the id <Id>{id}</Id>.
                  </>
                ) : undefined
              }
              onRetry={missing ? undefined : () => void q.refetch()}
            />
            <p>
              <Link
                href="/fund/room"
                className="text-label text-brand underline underline-offset-2"
              >
                See every debate
              </Link>
            </p>
          </>
        ) : !debate ? (
          <div
            role="status"
            aria-label="Loading the debate"
            className="space-y-4"
          >
            {[0, 1, 2].map((k) => (
              <Skeleton key={k} shape="block" className="h-40" />
            ))}
          </div>
        ) : (
          <>
            <ol aria-label="The debate, in order" className="space-y-4">
              {timeline(debate).map((s) => (
                <li
                  key={
                    s.kind === "turn" ? `t${s.turn.order}` : `c${s.check.stage}`
                  }
                >
                  {s.kind === "turn" ? (
                    <TurnCard turn={s.turn} nth={s.nth} />
                  ) : (
                    <CheckLine check={s.check} />
                  )}
                </li>
              ))}
            </ol>
            {debate.status === "running" && (
              <p
                role="status"
                className="flex items-center gap-2 text-label text-ink-soft"
              >
                <span
                  aria-hidden
                  className="size-2 animate-pulse rounded-full bg-brand motion-reduce:animate-none"
                />
                The agents are debating. Each turn appears here once it has
                passed its checks
                {q.live === "polling" ? "" : ", as soon as it is stored"}.
              </p>
            )}
            <Decided debate={debate} />
          </>
        )}
      </div>
      {debate?.status === "awaiting_decision" && (
        <DecisionBar debate={debate} />
      )}
    </main>
  );
}
