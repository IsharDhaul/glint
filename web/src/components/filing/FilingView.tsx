"use client";

import Link from "next/link";
import { useId, useRef, type ReactNode } from "react";
import { AddToWatchlist } from "@/components/company/AddToWatchlist";
import { builtName, titleName } from "@/components/filing/title";
import { useSkyOpen } from "@/components/sky/useSkyActs";
import { useSkyFocus } from "@/components/sky/useSkyFocus";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { Provenance } from "@/components/ui/Provenance";
import { Reveal } from "@/components/ui/Reveal";
import { Skeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/States";
import { DateText, Id } from "@/components/ui/Type";
import { isMockMode } from "@/lib/api/config";
import { useFilingText, useSearch } from "@/lib/api/hooks";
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
import { formatCount, formatDate } from "@/lib/format";

const WRAP = "mx-auto w-full max-w-290 px-4 sm:px-10";
// A card over the sky (DUNE.md §3: 86% of the card colour). Every figure below the header sits
// on one, so the page's body can be open to the sky (useSkyOpen).
const CARD = "rounded-panel bg-paper-sky shadow-card ring-1 ring-line";

/**
 * One part of the filing (the mock canvas's Filing artboard): a one-word label in plain words,
 * a line saying what the part holds, then the content at the page's full measure.
 */
function Part({
  stage,
  about,
  children,
}: {
  stage: string;
  about: ReactNode;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className={`${WRAP} py-10`}>
      <div className="mb-4 flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2
          id={id}
          className="font-display text-prose font-semibold text-brand-soft"
        >
          {stage}
        </h2>
        <p className="text-meta text-muted">{about}</p>
      </div>
      {children}
    </section>
  );
}

/**
 * The filing's own words, with the phrases the reader found inside them marked. `lead` is the
 * one line that opens the page, set large in the display face as a title is; every other
 * quotation reads in the body face (DUNE.md §4).
 */
function Quote({
  excerpt,
  inner = [],
  f,
  lead = false,
}: {
  excerpt: Excerpt;
  inner?: readonly Excerpt[];
  f: FilingText;
  lead?: boolean;
}) {
  return (
    <figure>
      <blockquote
        className={
          lead
            ? "max-w-195 font-display text-title font-medium text-ink"
            : "max-w-165 text-report text-ink"
        }
      >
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

/** One row of the fine print: what it is, then the value. */
function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-x-3 border-t border-line py-1.5 first:border-t-0 sm:grid-cols-[10.5rem_minmax(0,1fr)]">
      <dt className="text-muted">{label}</dt>
      <dd className="min-w-0 text-ink-soft">{children}</dd>
    </div>
  );
}

function Body({ f }: { f: FilingText }) {
  const groups = riskGroups(f.risk_headings);
  const risks = f.risk_headings.filter((h) => h.level !== 1).length;
  const { found, absent } = keywordSplit(f);
  const sizes = sectionSizes(f);
  const edgar = sourceHref(f.url);
  // The risk list is the page's primary card: the one box the sky points at. No rail outside Home.
  const primary = useRef<HTMLDivElement>(null);
  useSkyFocus(primary, { rail: false, disabled: groups.length === 0 });
  return (
    <>
      <Part stage="Business" about="In one line, in the company's own words.">
        {f.one_liner ? (
          <Quote excerpt={f.one_liner} f={f} lead />
        ) : (
          <Missing>{nullReasonText(f.one_liner_null_reason)}</Missing>
        )}
      </Part>

      <Part
        stage="Revenue"
        about="Who it depends on: sentences that name a customer at 10% or more of revenue or receivables."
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
        stage="Dates"
        about="Sentences that give a date on which something expires or ends."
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

      <Part
        stage="Risks"
        about="What the filing warns about, under the company's own headings."
      >
        {groups.length === 0 ? (
          <Missing>{nullReasonText(f.risk_headings_null_reason)}</Missing>
        ) : (
          <Reveal className="max-w-200">
          <div ref={primary} className={`${CARD} space-y-7 p-5`}>
            <p className="text-label text-ink-soft">
              <span className="num font-semibold text-ink">
                {formatCount(risks)}
              </span>{" "}
              risk factors, as the company lists them.
            </p>
            {groups.map((g, i) => (
              <div key={g.title ?? i}>
                {g.title && (
                  <h3 className="text-prose font-semibold text-ink">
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
          </Reveal>
        )}
      </Part>

      <Part
        stage="Words"
        about="How often the filing uses words that often go with trouble. A count asks where to read; it isn't a verdict."
      >
        {f.keywords === null ? (
          <Missing>{nullReasonText(f.searched_null_reason)}</Missing>
        ) : (
          <>
            {found.length > 0 && (
              <Reveal className="max-w-200">
              <ul className={`${CARD} divide-y divide-line px-4`}>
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
              </Reveal>
            )}
            {absent.length > 0 && (
              <p className="mt-4 text-label text-ink-soft">
                Searched for and not found: {absent.join(", ")}.
              </p>
            )}
          </>
        )}
      </Part>

      <Part
        stage="Sections"
        about="Every section of the filing, with its length. The longest sections are where the company had the most to say."
      >
        <Reveal className="max-w-200">
        <ol className={`${CARD} space-y-2 p-5`}>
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
        </Reveal>
      </Part>

      <Part stage="Details" about="Accession, documents, dates.">
        <h3 className="font-display text-headline font-medium text-ink">
          The fine print
        </h3>
        <Reveal className="mt-4 max-w-200">
        <dl className={`${CARD} px-5 py-3 text-label`}>
          <Fact label="Filing">
            {f.form} filed{" "}
            <DateText iso={f.filed}>{formatDate(f.filed)}</DateText>
          </Fact>
          {f.report_date && (
            <Fact label="Period">
              Fiscal year to{" "}
              <DateText iso={f.report_date}>
                {formatDate(f.report_date)}
              </DateText>
            </Fact>
          )}
          <Fact label="Accession">
            <Id>{f.accession}</Id>
          </Fact>
          <Fact label="Documents">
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
          </Fact>
          <Fact label="Read by">
            Extractor <Id>{f.extractor_version}</Id>; no model was used.
          </Fact>
        </dl>
        </Reveal>
        <p className="mt-4 max-w-160 text-label text-ink-soft">
          Every quotation above is the document&apos;s text at a recorded
          position, unchanged.
        </p>
        {edgar && (
          <p className="mt-2 text-label">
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
      </Part>
    </>
  );
}

/**
 * The annual report (HANDOFF.md §5; labels and layout from the mock canvas's Filing artboard): a
 * company's latest 10-K read from what matters most down to the fine print, in the filing's own
 * words. Nothing here is written or chosen by a model: the engine's extractor finds sentences by
 * rule and records where each one sits. The page never fetches a filing; with none on disk it
 * says what to run.
 */
export function FilingView({ ticker }: { ticker: string }) {
  const q = useFilingText(ticker);
  const f = q.data?.filing ?? null;
  const reason = q.data?.null_reason ?? null;
  const edgar = f ? sourceHref(f.url) : null;
  useSkyOpen(); // every figure below the header sits on a card (e2e/sky.spec.ts checks it)
  // The title names the company as the rest of the app does, by the build's name for it ("Adobe");
  // the filing's own name ("ADOBE INC.") stays in the provenance line. Search is asked, not the
  // company route: it answers a ticker the build does not have with an empty list, where the
  // company route answers with an error, and a sample filing's company may not be in the build.
  const search = useSearch(ticker);
  const company = titleName({ built: builtName(search.data?.results, ticker), asking: search.isPending, filed: f?.company_name ?? null, ticker });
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
        // "Adobe annual report": the build's name, else the filing's own, else the ticker (./title.ts).
        title={`${company} annual report`}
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
