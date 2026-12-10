"use client";

import { useSkyOpen } from "@/components/sky/useSkyActs";
import Link from "next/link";
import { type FormEvent, type ReactNode, useId, useRef, useState, useSyncExternalStore } from "react";
import { useSkyFocus } from "@/components/sky/useSkyFocus";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { PageHeader } from "@/components/ui/PageHeader";
import { Reveal } from "@/components/ui/Reveal";
import { ReduceMotionToggle } from "@/components/PrefsToggles";
import { Skeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/States";
import { notify } from "@/components/ui/Toast";
import { ToggleGroup } from "@/components/ui/ToggleGroup";
import { DateText, Id } from "@/components/ui/Type";
import { ApiError } from "@/lib/api/client";
import { useFund, useFundMandate, useMeta, usePutMandate, useUsage } from "@/lib/api/hooks";
import { sendCommand } from "@/lib/commands";
import { formatCount, formatDate, formatDateEt, formatDateTimeEt, formatFrac, formatUsd } from "@/lib/format";
import { applyPref, DENSITY_KEY, type Density } from "@/lib/prefs";
import { LIMIT_ROWS, limitInput, limitsFrom, limitText, limitUnit, type Limits, sameLimits, spendGroups, spentShare } from "@/lib/settings";

const FIELD = "h-ctl w-28 rounded-control border bg-well px-3 text-right text-label text-ink";
const DENSITIES = [
  { value: "compact", label: "Compact" },
  { value: "comfortable", label: "Roomy" },
] as const;

/**
 * A settings section: its name and what it is on the left, its content on the right. It rises as
 * it enters (MOTION.md §5). `primary` is the one section the sky points at: the mandate.
 */
function Section({ id, title, about, primary = false, children }: { id: string; title: string; about: string; primary?: boolean; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  useSkyFocus(box, { rail: false, disabled: !primary }); // no rail outside Home
  return (
    <Reveal as="section" aria-labelledby={id} className="border-t border-line py-9">
      <div ref={box} className="grid gap-x-12 gap-y-5 md:grid-cols-[16rem_minmax(0,1fr)]">
        <div>
          <h2 id={id} className="font-display text-title font-medium text-ink">
            {title}
          </h2>
          <p className="mt-1.5 text-label text-ink-soft">{about}</p>
        </div>
        <div className="min-w-0 text-label">{children}</div>
      </div>
    </Reveal>
  );
}

/** A label, its small print, and a value in a quiet box on the right. */
function Row({ label, hint, value }: { label: string; hint?: ReactNode; value: ReactNode }) {
  return (
    <li className="flex items-center gap-4 border-t border-line py-2.5 first:border-t-0">
      <span className="min-w-0 flex-1 text-ink-soft">
        {label}
        {hint && <span className="block text-meta text-muted">{hint}</span>}
      </span>
      <span className="num min-w-14 rounded-control border border-line-strong bg-well px-3 py-1.5 text-right text-ink">{value}</span>
    </li>
  );
}

/** A thin meter: how much of something is used. The share is 0 to 1. */
function Meter({ share, label }: { share: number; label: string }) {
  return (
    <svg role="img" aria-label={label} viewBox="0 0 100 2" preserveAspectRatio="none" className="mt-2 block h-1.5 w-full overflow-hidden rounded-full">
      <rect width="100" height="2" className="fill-line" />
      <rect width={Math.max(share * 100, share > 0 ? 1 : 0)} height="2" className="fill-brand" />
    </svg>
  );
}

function MandateForm({ current, version, onDone }: { current: Limits; version: number; onDone: () => void }) {
  const [typed, setTyped] = useState<Record<string, string>>(() => Object.fromEntries(LIMIT_ROWS.map((r) => [r.key, limitInput(r, current)])));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const put = usePutMandate();
  const base = useId();
  const proposed = limitsFrom(current, typed);
  const unchanged = proposed.limits !== null && sameLimits(proposed.limits, current);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (put.isPending) return;
    if (proposed.errors) return setErrors(proposed.errors);
    setErrors({});
    put.mutate(proposed.limits, {
      onSuccess: (res) => {
        notify(`Mandate version ${formatCount(res.mandate.version)} is in force`);
        onDone();
      },
    });
  };
  return (
    <form onSubmit={submit} noValidate>
      <ul className="divide-y divide-line">
        {LIMIT_ROWS.map((r) => {
          const id = `${base}-${r.key}`;
          const err = errors[r.key];
          return (
            <li key={r.key} className="py-2.5">
              <div className="flex items-center gap-3">
                <label htmlFor={id} className="min-w-0 flex-1 text-label text-ink">
                  {r.label}
                  <span className="block text-meta text-muted">{r.hint}</span>
                </label>
                <input
                  id={id}
                  inputMode="decimal"
                  autoComplete="off"
                  value={typed[r.key] ?? ""}
                  onChange={(e) => setTyped((t) => ({ ...t, [r.key]: e.target.value }))}
                  aria-invalid={err ? true : undefined}
                  aria-describedby={err ? `${id}-err` : undefined}
                  className={`${FIELD} ${err ? "border-neg" : "border-line-strong"}`}
                />
                <span className="w-16 text-meta text-muted">{limitUnit(r)}</span>
              </div>
              {err && (
                <p id={`${id}-err`} className="mt-1 text-right text-meta text-neg">
                  {err}
                </p>
              )}
            </li>
          );
        })}
      </ul>
      <p className="mt-3 text-meta text-muted">Short positions stay off: this fund holds long positions and cash only.</p>
      {put.error && (
        <p role="alert" className="mt-2 text-label text-neg">
          {put.error instanceof ApiError ? put.error.message : "The mandate wasn't changed. Try again."}
        </p>
      )}
      <div className="mt-4 flex justify-end gap-2">
        <Button onClick={onDone}>Keep version {formatCount(version)}</Button>
        <Button type="submit" variant="primary" disabled={unchanged || put.isPending}>
          Set version {formatCount(version + 1)}
        </Button>
      </div>
    </form>
  );
}

function MandateSection() {
  const fund = useFund();
  const hasFund = !!fund.data?.fund;
  const mandate = useFundMandate(hasFund);
  const [editing, setEditing] = useState(false);
  const m = mandate.data?.mandate;
  return (
    <Section id="settings-mandate" title="Mandate" primary about="The limits every trade is checked against, twice. A change makes a new version; decisions already made keep the version they were made under.">
      {fund.error || mandate.error ? (
        <ErrorState source="The mandate" onRetry={() => void (fund.error ? fund.refetch() : mandate.refetch())} />
      ) : !fund.data || (hasFund && !m) ? (
        <div role="status" aria-label="Loading the mandate">
          <Skeleton shape="block" className="h-64" />
        </div>
      ) : !m ? (
        <p className="text-ink-soft">
          There is no fund yet, so there is no mandate.{" "}
          <Link href="/fund" className="text-brand underline underline-offset-2">
            Start the paper fund
          </Link>{" "}
          and its first mandate comes from the config.
        </p>
      ) : (
        <>
          <ul aria-label="Mandate limits">
            {LIMIT_ROWS.filter((r) => r.group === "limit").map((r) => (
              <Row key={r.key} label={r.label} hint={r.hint} value={limitText(r, m.limits)} />
            ))}
            <Row label="Short positions" hint="long positions and cash only" value={m.limits.allow_shorts ? "Allowed" : "Not allowed"} />
          </ul>
          <h3 className="mt-6 font-semibold text-ink">Trading costs assumed</h3>
          <ul aria-label="Trading costs assumed" className="mt-1">
            {LIMIT_ROWS.filter((r) => r.group === "cost").map((r) => (
              <Row key={r.key} label={r.label} hint={r.hint} value={limitText(r, m.limits)} />
            ))}
          </ul>
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
            <p className="text-meta text-muted">
              Version {formatCount(m.version)}, set <DateText iso={m.created_at}>{formatDate(m.created_at)}</DateText>.
            </p>
            <Button onClick={() => setEditing(true)}>Change the mandate</Button>
          </div>
          <Dialog open={editing} onOpenChange={setEditing} title="Change the mandate" description="This sets a new version for every decision from now on. Nothing already decided changes.">
            <MandateForm key={m.version} current={m.limits} version={m.version} onDone={() => setEditing(false)} />
          </Dialog>
        </>
      )}
    </Section>
  );
}

function AutonomySection() {
  const fund = useFund();
  const mode = fund.data?.fund?.mode;
  return (
    <Section id="settings-autonomy" title="Autonomy" about="Letting the agents trade without your approval is earned, not switched on.">
      <div className="flex flex-wrap items-center gap-3">
        <span role="img" aria-label={mode === "autonomous" ? "Mode: agents decide" : "Mode: you approve every trade"} className="inline-flex overflow-hidden rounded-control border border-line-strong">
          <span className={`px-4 py-2 font-semibold ${mode === "autonomous" ? "text-ink-soft" : "bg-brand text-on-brand"}`}>You approve</span>
          <span className={`px-4 py-2 ${mode === "autonomous" ? "bg-brand font-semibold text-on-brand" : "text-ink-soft"}`}>Agents decide</span>
        </span>
        <span className="text-meta text-muted">Locked</span>
      </div>
      <p className="mt-3 max-w-prose text-ink-soft">
        Every trade waits for your decision in the agent room. The switch opens only after a long record of decisions you approved and reviewed, and a deep enough fall from the fund&apos;s high hands control back to you. That gate and its progress aren&apos;t built yet, so there is nothing to
        switch.
      </p>
      <p className="mt-2">
        <Link href="/fund/room" className="text-brand underline underline-offset-2">
          Open the agent room
        </Link>
      </p>
    </Section>
  );
}

function BudgetSection() {
  const usage = useUsage();
  const u = usage.data;
  return (
    <Section id="settings-budget" title="Model budget" about="What the AI may spend. Nothing runs when a page loads; a model is called only when you ask for something it writes.">
      {usage.error ? (
        <ErrorState source="Model spend" onRetry={() => void usage.refetch()} />
      ) : !u ? (
        <div role="status" aria-label="Loading model spend">
          <Skeleton shape="block" className="h-24" />
        </div>
      ) : (
        <>
          {/* The spend sits in a well (DUNE.md §3), so its figures are never straight on the sky. */}
          <div className="rounded-control bg-well p-4">
          <p className="flex justify-between gap-3">
            <span className="text-ink-soft">
              Month from <DateText iso={u.month}>{formatDate(u.month)}</DateText>
            </span>
            <span className="num font-semibold text-ink">
              {formatUsd(u.spent_usd)} of {formatUsd(u.monthly_budget_usd)}
            </span>
          </p>
          <Meter share={spentShare(u)} label={`${formatFrac(spentShare(u))} of the monthly budget spent`} />
          {spentShare(u) >= u.warn_fraction && <p className="mt-2 text-caution">Most of this month&apos;s budget is spent. Model calls stop at the budget.</p>}
          <dl className="mt-4 flex flex-wrap gap-x-8 gap-y-2 text-ink-soft">
            <div>
              <dt className="inline">Cap for one run </dt>
              <dd className="num inline font-semibold text-ink">{formatUsd(u.run_budget_usd)}</dd>
            </div>
            {spendGroups(u).map((g) => (
              <div key={g.label}>
                <dt className="inline">{g.label} </dt>
                <dd className="num inline font-semibold text-ink">{formatUsd(g.cost)}</dd>
              </div>
            ))}
            <div>
              <dt className="inline">Model calls </dt>
              <dd className="num inline font-semibold text-ink">{formatCount(u.calls)}</dd>
            </div>
            <div>
              <dt className="inline">Answered from the cache, free </dt>
              <dd className="num inline font-semibold text-ink">{formatCount(u.cache_hits)}</dd>
            </div>
          </dl>
          </div>
          {!u.model_available && <p className="mt-3 text-meta text-muted">No API key is set, so no model can be called and nothing can be spent.</p>}
        </>
      )}
    </Section>
  );
}

function useDensity(): Density {
  return useSyncExternalStore(
    (notifyChange) => {
      const obs = new MutationObserver(notifyChange);
      obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-density"] });
      return () => obs.disconnect();
    },
    () => (document.documentElement.dataset.density as Density | undefined) ?? "compact",
    () => "compact",
  );
}

function AppearanceSection() {
  const density = useDensity();
  return (
    <Section id="settings-appearance" title="Appearance" about="How Glint looks in this browser.">
      <div className="flex flex-wrap items-center gap-x-8 gap-y-3">
        <span className="flex items-center gap-3 text-ink-soft">
          Rows
          <ToggleGroup label="Row density" value={density} onChange={(v: Density) => applyPref("density", v, DENSITY_KEY)} options={DENSITIES} />
        </span>
        <ReduceMotionToggle id="settings-motion" />
        <Button onClick={() => sendCommand({ kind: "show-shortcuts" })}>Keyboard shortcuts</Button>
      </div>
      <p className="mt-3 text-meta text-muted">Reduce motion holds the sky still and shows every animation&apos;s end state. Glint also follows your system&apos;s setting.</p>
      <p className="mt-3 text-meta text-muted">The theme is Night. A light theme exists but isn&apos;t finished, so it has no switch.</p>
    </Section>
  );
}

function DataSection() {
  const meta = useMeta();
  const m = meta.data;
  return (
    <Section id="settings-data" title="Data" about="Where the numbers were last refreshed, and how to refresh and back them up.">
      {meta.error ? (
        <ErrorState source="Build info" onRetry={() => void meta.refetch()} />
      ) : !m ? (
        <div role="status" aria-label="Loading build info">
          <Skeleton shape="block" className="h-32" />
        </div>
      ) : (
        <ul aria-label="Data">
          <Row
            label="Last build"
            hint={
              <>
                build <Id>{m.build_id ?? "none"}</Id>
                {m.synthetic && ", synthetic data"}
              </>
            }
            value={<DateText iso={m.built_at}>{formatDateTimeEt(m.built_at)}</DateText>}
          />
          <Row label="Filings as of" hint="SEC filings, the first tier of source" value={<DateText iso={m.as_of.fundamentals}>{formatDateEt(m.as_of.fundamentals)}</DateText>} />
          <Row label="Prices at the close of" hint="market data, a second tier of source" value={<DateText iso={m.as_of.prices}>{formatDate(m.as_of.prices)}</DateText>} />
          <Row label="Companies in the build" value={m.universe_counts ? formatCount(m.universe_counts.companies) : "unknown"} />
          <Row label="Refresh" hint="the daily job runs it at 09:15 London once installed with make schedule-install" value={<Id>glint refresh</Id>} />
          <Row label="Back up your data" hint="screens, watchlists, reports and the fund's ledger" value={<Id>glint user backup</Id>} />
        </ul>
      )}
    </Section>
  );
}

/**
 * Settings (HANDOFF.md §5): the mandate, autonomy, model budget, appearance and data. Reading
 * the page calls no model. The mandate is the only thing here that changes how the fund
 * behaves, and changing it writes a new version, never an edit.
 */
export function SettingsPage() {
  useSkyOpen(); // every value sits in a well: the boxed values, and the spend block
  return (
    <main>
      <PageHeader photo="settings" title="Settings" lead="Your mandate, your budget and the rules the agents cannot change." />
      <div className="mx-auto w-full max-w-290 px-4 pb-16 sm:px-10">
        <MandateSection />
        <AutonomySection />
        <BudgetSection />
        <AppearanceSection />
        <DataSection />
      </div>
    </main>
  );
}
