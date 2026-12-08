"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useId, useState } from "react";
import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/PageHeader";
import { Select } from "@/components/ui/Select";
import { Skeleton } from "@/components/ui/Skeleton";
import { EmptyState, ErrorState } from "@/components/ui/States";
import { Surface } from "@/components/ui/Surface";
import { DateText } from "@/components/ui/Type";
import { ApiError } from "@/lib/api/client";
import { useDebates, useUsage } from "@/lib/api/hooks";
import type { components } from "@/lib/api/types";
import { formatDateTimeEt, formatUsd } from "@/lib/format";
import { STATUS_LABEL } from "@/lib/room";
import { startBlocked, useStartDebate } from "./stream";

type Action = components["schemas"]["TradeAction"];

const ACTIONS: readonly { value: Action; label: string }[] = [
  { value: "buy", label: "Buy (a name the fund doesn't hold)" },
  { value: "add", label: "Add to a holding" },
  { value: "trim", label: "Trim a holding" },
  { value: "sell", label: "Sell a holding" },
];

/**
 * Start a debate on one company (WT-54). It calls a model, so the panel shows what this month
 * has spent and the cap on one run, from the engine; it says why it can't start when it can't.
 */
function StartDebate() {
  const router = useRouter();
  const usage = useUsage();
  const start = useStartDebate();
  const [ticker, setTicker] = useState("");
  const [action, setAction] = useState<Action>("buy");
  const tickerId = useId();
  const u = usage.data;
  const blocked = u ? startBlocked(u) : null;
  const name = ticker.trim().toUpperCase();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!name || blocked || start.isPending) return;
    start.mutate(
      { ticker: name, action, direction: "long" },
      { onSuccess: (res) => router.push(`/fund/room/${res.debate.id}`) },
    );
  };
  const err = start.error;
  const noReport =
    err instanceof ApiError && err.status === 422 && err.body?.error === "INVALID_REQUEST";
  return (
    <Surface kind="card" className="mb-6 p-5">
      <h2 className="font-display text-title font-medium text-ink">
        Start a debate
      </h2>
      <p className="mt-1 max-w-165 text-label text-ink-soft">
        The analyst proposes a trade in one company, the risk manager pushes
        back, the analyst may revise once and the portfolio manager makes the
        call; code checks the mandate between turns. The company needs a
        research report on the current build. It ends at your decision.
      </p>
      <form
        onSubmit={submit}
        className="mt-4 flex flex-wrap items-end gap-3"
        aria-label="Start a debate"
      >
        <div>
          <label htmlFor={tickerId} className="text-label text-ink">
            Ticker
          </label>
          <input
            id={tickerId}
            value={ticker}
            onChange={(e) => setTicker(e.target.value)}
            maxLength={12}
            autoComplete="off"
            spellCheck={false}
            placeholder="ADBE"
            disabled={start.isPending}
            className="num mt-1 block h-ctl w-32 rounded-control border border-line-strong bg-well px-3 text-label text-ink placeholder:text-muted"
          />
        </div>
        <Select
          label="What to debate"
          value={action}
          onChange={setAction}
          options={ACTIONS}
        />
        <Button
          type="submit"
          variant="primary"
          disabled={!name || !u || blocked !== null || start.isPending}
        >
          {start.isPending ? "Starting…" : "Start the debate"}
        </Button>
      </form>
      {u ? (
        <p className="mt-3 text-meta text-muted">
          Model spend this month{" "}
          <span className="num text-ink-soft">
            {formatUsd(u.spent_usd)} of {formatUsd(u.monthly_budget_usd)}
          </span>
          ; one run is capped at{" "}
          <span className="num text-ink-soft">
            {formatUsd(u.run_budget_usd)}
          </span>
          , and the run stops there. Paper money only.
        </p>
      ) : usage.error ? (
        <p className="mt-3 text-meta text-muted">
          Model spend can&apos;t be read right now, so a debate can&apos;t be
          started.
        </p>
      ) : (
        <Skeleton shape="line" width="20rem" className="mt-3" />
      )}
      {blocked && (
        <p role="note" className="mt-2 text-label text-ink-soft">
          {blocked}
        </p>
      )}
      {err && (
        <p role="alert" className="mt-2 text-label font-semibold text-neg">
          {err instanceof ApiError
            ? err.message
            : "The debate didn't start. Nothing was spent."}{" "}
          {noReport && start.variables && (
            // The company that was refused, not whatever is typed now.
            <Link
              href={`/research/${encodeURIComponent(start.variables.ticker)}`}
              className="font-normal text-brand underline underline-offset-2"
            >
              Make its research report
            </Link>
          )}
        </p>
      )}
    </Surface>
  );
}

/** Every debate, newest first (WT-48), and starting a new one (WT-54). */
export function RoomIndex() {
  const q = useDebates();
  const debates = q.data?.debates ?? [];
  return (
    <main>
      <PageHeader
        photo="room-mushrooms"
        crumb={
          <Link href="/fund" className="underline underline-offset-2">
            Your fund
          </Link>
        }
        title="Agent room"
        lead="Where a trade is argued before it reaches you. The analyst proposes, the risk manager pushes back, the portfolio manager sizes; code checks the mandate between turns. Every order needs your approval. Paper money only."
      />
      <div className="mx-auto w-full max-w-290 px-4 pb-16 sm:px-10">
        <StartDebate />
        {q.error ? (
          <ErrorState
            source="The list of debates"
            onRetry={() => void q.refetch()}
          />
        ) : !q.data ? (
          <div role="status" aria-label="Loading debates" className="space-y-3">
            <Skeleton shape="block" className="h-20" />
          </div>
        ) : debates.length === 0 ? (
          <EmptyState title="No debates yet">
            Start one above, or run glint fund run to have the agents debate
            the candidates from your saved screens. Either costs model money,
            capped per run.
          </EmptyState>
        ) : (
          <ul aria-label="Debates" className="space-y-3">
            {debates.map((d) => (
              <li key={d.id}>
                <Link
                  href={`/fund/room/${d.id}`}
                  className="group block rounded-panel"
                >
                  <Surface
                    kind="card"
                    className="flex flex-wrap items-center gap-x-6 gap-y-1 p-5 transition-colors duration-150 ease-out group-hover:border-line-strong"
                  >
                    <span className="num font-display text-title font-medium text-ink">
                      {d.ticker}
                    </span>
                    <span
                      className={`text-label ${d.status === "awaiting_decision" ? "font-semibold text-ink" : "text-ink-soft"}`}
                    >
                      {STATUS_LABEL[d.status]}
                    </span>
                    <span className="ml-auto text-meta text-muted">
                      Opened{" "}
                      <DateText iso={d.created_at}>
                        {formatDateTimeEt(d.created_at)}
                      </DateText>
                    </span>
                  </Surface>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </main>
  );
}
