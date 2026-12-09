"use client";

import Link from "next/link";
import { useId, type ReactNode } from "react";
import { AddToWatchlist } from "@/components/company/AddToWatchlist";
import { Backdrop } from "@/components/ui/Backdrop";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { Provenance } from "@/components/ui/Provenance";
import { Skeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/States";
import { DateText, Id } from "@/components/ui/Type";
import { isMockMode } from "@/lib/api/config";
import { useCompany, useFilingText } from "@/lib/api/hooks";
import { shownName } from "@/lib/names";
import { sourceHref } from "@/lib/company";
import {
  type Excerpt,
  type FilingText,
  keywordSplit,
  marked,
  nullReasonText,
  riskGroups,
  sectionSizes,
  sectionTitle,
} from "@/lib/filing";
import type { Place } from "@/lib/sky";
import { formatCount, formatDate } from "@/lib/format";

const WRAP = "mx-auto w-full max-w-290 px-4 sm:px-10";

function Part({
  title,
  lead,
  children,
}: {
  title: string;
  lead?: ReactNode;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className={`${WRAP} py-12`}>
      <div className="grid gap-x-12 gap-y-5 lg:grid-cols-[18rem_minmax(0,1fr)]">
        <div>
          <h2
            id={id}
            className="font-display text-headline font-medium text-ink"
          >
            {title}
          </h2>
          {lead && <p className="mt-2 text-label text-ink-soft">{lead}</p>}
        </div>
        <div className="min-w-0">{children}</div>
      </div>
    </section>
  );
}

/** Water between the parts: the filing runs from what matters most down to the fine print. */
const Water = ({ photo }: { photo: Place }) => (
  <Backdrop photo={photo} shade="tile" className="h-36 sm:h-48" />
);

/** The filing's own words, with the phrases the reader found inside them marked. */
function Quote({
  excerpt,
  inner = [],
  f,
}: {
  excerpt: Excerpt;
  inner?: readonly Excerpt[];
  f: FilingText;
}) {
  return (
    <figure>
      <blockquote className="max-w-165 font-display text-report text-ink">
        {marked(excerpt, inner).map((r, i) =>
          r.mark ? (
            <mark
              key={i}
              className="rounded-control bg-raised px-0.5 text-ink shadow-[inset_0_-2px_0_var(--brand)]"
            >
              {r.text}
            </mark>
          ) : (
            r.text
          ),
        )}
      </blockquote>
      <figcaption className="mt-1.5 text-meta text-muted">
        {sectionTitle(f, excerpt.section)}
      </figcaption>
    </figure>
  );
}

const Missing = ({ children }: { children: ReactNode }) => (
  <p className="text-label text-ink-soft">{children}</p>
);

function Body({ f }: { f: FilingText }) {
  const groups = riskGroups(f.risk_headings);
  const risks = f.risk_headings.filter((h) => h.level !== 1).length;
  const { found, absent } = keywordSplit(f);
  const sizes = sectionSizes(f);
  const edgar = sourceHref(f.url);
  return (
    <>
      <Part
        title="What it does"
        lead="The company's own one-line description of its business."
      >
        {f.one_liner ? (
          <Quote excerpt={f.one_liner} f={f} />
        ) : (
          <Missing>{nullReasonText(f.one_liner_null_reason)}</Missing>
        )}
      </Part>

      <Water photo="filing-falls-strip" />

      <Part
        title="Who it depends on"
        lead="Sentences that name a customer at 10% or more of revenue or receivables."
      >
        {f.customers === null ? (
          <Missing>{nullReasonText(f.searched_null_reason)}</Missing>
        ) : f.customers.length === 0 ? (
          <Missing>
            Searched the filing; no customer at 10% or more is named.
          </Missing>
        ) : (
          <ul className="space-y-6">
            {f.customers.map((c) => (
              <li key={c.excerpt.start}>
                <Quote excerpt={c.excerpt} inner={c.percents} f={f} />
              </li>
            ))}
          </ul>
        )}
      </Part>

      <Part
        title="Dates to watch"
        lead="Sentences that give a date on which something expires or ends."
      >
        {f.expiries === null ? (
          <Missing>{nullReasonText(f.searched_null_reason)}</Missing>
        ) : f.expiries.length === 0 ? (
          <Missing>Searched the filing; no dated expiry was found.</Missing>
        ) : (
          <ul className="space-y-6">
            {f.expiries.map((e) => (
              <li
                key={e.excerpt.start}
                className="grid gap-x-6 gap-y-1 sm:grid-cols-[11rem_minmax(0,1fr)]"
              >
                <p className="font-display text-title font-medium text-ink">
                  {e.date.text}
                </p>
                <Quote excerpt={e.excerpt} inner={[e.date]} f={f} />
              </li>
            ))}
          </ul>
        )}
      </Part>

      <Water photo="filing-stream-strip" />

      <Part
        title="What could go wrong"
        lead={
          f.risk_headings.length > 0 ? (
            <>
              The <span className="num text-ink">{formatCount(risks)}</span>{" "}
              risk factors the company lists, by its own headings.
            </>
          ) : undefined
        }
      >
        {groups.length === 0 ? (
          <Missing>{nullReasonText(f.risk_headings_null_reason)}</Missing>
        ) : (
          <div className="space-y-8">
            {groups.map((g, i) => (
              <div key={g.title ?? i}>
                {g.title && (
                  <h3 className="font-display text-title font-medium text-ink">
                    {g.title}
                  </h3>
                )}
                <ul className="mt-2 max-w-165 list-disc space-y-1.5 pl-5 text-label text-ink-soft">
                  {g.risks.map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        )}
      </Part>

      <Part
        title="Words worth a second look"
        lead="How often the filing uses words that often go with trouble. A count asks where to read; it isn't a verdict."
      >
        {f.keywords === null ? (
          <Missing>{nullReasonText(f.searched_null_reason)}</Missing>
        ) : (
          <>
            {found.length > 0 && (
              <ul className="divide-y divide-line border-y border-line">
                {found.map((k) => (
                  <li
                    key={k.keyword}
                    className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 py-2.5"
                  >
                    <span className="text-label text-ink">{k.keyword}</span>
                    <span className="num text-label font-semibold text-ink">
                      {formatCount(k.total)}
                    </span>
                    <span className="col-span-2 text-meta text-muted">
                      {Object.entries(k.by_section)
                        .sort((a, b) => b[1] - a[1])
                        .map(
                          ([key, n]) =>
                            `${sectionTitle(f, key)}: ${formatCount(n)}`,
                        )
                        .join("; ")}
                      {k.boilerplate_skipped > 0 &&
                        `. ${formatCount(k.boilerplate_skipped)} more in standard wording, not counted.`}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {absent.length > 0 && (
              <p className="mt-4 text-label text-ink-soft">
                Searched for and not found: {absent.join(", ")}.
              </p>
            )}
          </>
        )}
      </Part>

      <Water photo="filing-stream" />

      <Part
        title="Where the words are"
        lead="Every section of the filing, with its length. The longest sections are where the company had the most to say."
      >
        <ol className="space-y-2">
          {sizes.map(({ section, chars, share }) => (
            <li
              key={`${section.document}-${section.key}`}
              className="grid gap-x-4 sm:grid-cols-[minmax(0,1fr)_7rem]"
            >
              <div className="min-w-0">
                <p className="truncate text-label text-ink-soft">
                  {section.title}
                </p>
                <div
                  aria-hidden
                  className="mt-1 h-1.5 overflow-hidden rounded-full bg-well"
                >
                  <div
                    className="h-full rounded-full bg-ink-soft"
                    style={{ width: `${Math.max(0.5, share * 100)}%` }}
                  />
                </div>
              </div>
              <p className="num text-meta text-muted sm:text-right">
                {formatCount(chars)} characters
              </p>
            </li>
          ))}
        </ol>
      </Part>

      <Backdrop photo="filing-lake" shade="side" className="mt-6">
        <section aria-label="The source" className={`${WRAP} py-16`}>
          <h2 className="font-display text-headline font-medium text-ink">
            The source
          </h2>
          <div className="mt-4 max-w-160 space-y-2 text-label text-ink">
            <p>
              {f.form} filed{" "}
              <DateText iso={f.filed}>{formatDate(f.filed)}</DateText>
              {f.report_date && (
                <>
                  , for the period to{" "}
                  <DateText iso={f.report_date}>
                    {formatDate(f.report_date)}
                  </DateText>
                </>
              )}
              . Accession <Id>{f.accession}</Id>.
            </p>
            <ul className="space-y-1">
              {f.documents.map((d) => (
                <li key={d.name}>
                  <Id>{d.name}</Id> ({d.type}):{" "}
                  {d.read
                    ? `read, ${formatCount(d.chars)} characters`
                    : `not read: ${d.reason}`}
                </li>
              ))}
            </ul>
            <p className="text-ink-soft">
              Every quotation above is the document&apos;s text at a recorded
              position, unchanged. Read by extractor{" "}
              <Id>{f.extractor_version}</Id>; no model was used.
            </p>
            {edgar && (
              <p>
                <a
                  href={edgar}
                  target="_blank"
                  rel="noreferrer noopener"
                  className="text-brand underline underline-offset-2"
                >
                  Open the filing on SEC EDGAR
                  <span className="sr-only"> (opens in a new tab)</span>
                </a>
              </p>
            )}
          </div>
        </section>
      </Backdrop>
    </>
  );
}

/**
 * The annual report (HANDOFF.md §5, water): a company's latest 10-K read from what matters most
 * down to the fine print, in the filing's own words. Nothing here is written or chosen by a
 * model: the engine's extractor finds sentences by rule and records where each one sits. The
 * page never fetches a filing; with none on disk it says what to run.
 */
export function FilingView({ ticker }: { ticker: string }) {
  const q = useFilingText(ticker);
  const f = q.data?.filing ?? null;
  const reason = q.data?.null_reason ?? null;
  const edgar = f ? sourceHref(f.url) : null;
  // The company's name is asked for only when there is no filing to name it (a sample filing's
  // ticker may not be in the build at all, and that lookup would fail).
  const c = useCompany(q.data && !f ? ticker : null).data?.company;
  return (
    <main>
      <PageHeader
        photo="filing"
        crumb={
          <>
            <Link
              href={`/screener/${encodeURIComponent(ticker)}`}
              className="inline-flex items-center gap-1 underline underline-offset-2"
            >
              <Icon name="chevron-right" className="rotate-180" />
              Screener
            </Link>
            <span>Filings</span>
            {f && (
              <Provenance
                kind="real"
                detail={`${f.company_name ?? ticker}'s ${f.form}, from SEC EDGAR`}
              />
            )}
          </>
        }
        // "Adobe annual report": the filing's own company name, else the build's, else the ticker.
        title={`${f?.company_name ?? (c ? shownName(c) : ticker)} annual report`}
        lead={
          f ? (
            <>
              <b className="num font-semibold">{ticker}</b> Form {f.form}
              {f.report_date && (
                <>
                  {" "}
                  for the year to{" "}
                  <DateText iso={f.report_date}>
                    {formatDate(f.report_date)}
                  </DateText>
                </>
              )}
              , filed <DateText iso={f.filed}>{formatDate(f.filed)}</DateText>.
              What matters most comes first.
            </>
          ) : (
            <>
              <b className="num font-semibold">{ticker}</b> The latest 10-K.
              What matters most comes first.
            </>
          )
        }
        actions={
          <>
            <Link
              href={`/research/${encodeURIComponent(ticker)}`}
              className="inline-flex h-ctl items-center rounded-control bg-brand px-3 text-label font-medium text-on-brand hover:bg-brand-soft"
            >
              Open research report
            </Link>
            <AddToWatchlist ticker={ticker} />
            {edgar && (
              <a
                href={edgar}
                target="_blank"
                rel="noreferrer noopener"
                className="inline-flex h-ctl items-center rounded-control border border-line-strong bg-paper px-3 text-label text-ink-soft hover:border-ink-soft"
              >
                Open on EDGAR
                <span className="sr-only"> (opens in a new tab)</span>
              </a>
            )}
          </>
        }
      />
      {q.error ? (
        <div className={`${WRAP} pb-16`}>
          <ErrorState
            source="The annual report"
            onRetry={() => void q.refetch()}
          />
        </div>
      ) : !q.data ? (
        <div
          role="status"
          aria-label="Loading the annual report"
          className={`${WRAP} space-y-3 pb-16`}
        >
          {[0, 1, 2, 3].map((k) => (
            <Skeleton key={k} shape="line" />
          ))}
        </div>
      ) : !f ? (
        <div className={`${WRAP} pb-16`}>
          <section
            aria-label="No filing to show"
            className="max-w-160 rounded-panel border border-dashed border-line-strong bg-paper p-6"
          >
            <p className="text-label font-semibold text-ink">
              {reason === "synthetic_build"
                ? `${ticker} is a synthetic company, so it has no filings.`
                : reason === "not_fetched"
                  ? "This filing hasn't been fetched to this machine yet."
                  : "There is no annual report to show."}
            </p>
            {reason !== "synthetic_build" && q.data.message && (
              <p className="mt-2 text-label text-ink-soft">{q.data.message}</p>
            )}
            <p className="mt-2 text-label text-ink-soft">
              Opening this page never downloads anything.
            </p>
            {reason === "synthetic_build" && isMockMode() && (
              <p className="mt-4">
                <Link
                  href="/research/AAPL/filing"
                  className="text-label text-brand underline underline-offset-2"
                >
                  See a real one: Apple&apos;s 10-K, from the engine&apos;s test
                  files
                </Link>
              </p>
            )}
          </section>
        </div>
      ) : (
        <Body f={f} />
      )}
    </main>
  );
}
