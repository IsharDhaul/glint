import { FadeScroller } from "@/components/ui/FadeScroller";
import Link from "next/link";
import type { ReactNode } from "react";
import { type Block, CLOSING, INTRO, METHODOLOGY, SECTOR_OVERRIDES } from "@/content/methodology";

export const metadata = { title: "About · Glint" };

// Renders web/src/content/methodology.ts (WT-10). All copy lives there; this file holds none.
// Wide screens set the contents as a ruled list in a sticky margin column beside the text; the
// reading order is unchanged (the heading, the intro, the contents, then the sections).
const TEXT = "min-w-0 lg:col-start-2";

export default function Page() {
  return (
    <main className="mx-auto w-full max-w-page space-y-8 px-4 py-6 lg:grid lg:grid-cols-[14rem_minmax(0,1fr)] lg:gap-x-16 lg:gap-y-10 lg:space-y-0 lg:px-gutter lg:py-8">
      <header className={`max-w-measure space-y-2 ${TEXT}`}>
        <h1 className="text-title font-semibold text-ink">About Glint</h1>
        <p className="text-prose text-ink-soft">
          <Inline text={INTRO} />
        </p>
      </header>
      <nav
        aria-label="Sections"
        className="lg:sticky lg:top-[calc(var(--banner-h)+var(--header-h)+1.5rem)] lg:col-start-1 lg:row-start-1 lg:self-start"
        style={{ gridRowEnd: `span ${METHODOLOGY.length + 2}` }}
      >
        <ul className="grid border-t-2 border-rule sm:grid-cols-2 sm:gap-x-6 lg:grid-cols-1">
          {METHODOLOGY.map((s) => (
            <li key={s.id} className="border-b border-line">
              <a href={`#${s.id}`} className="flex min-h-8 items-center py-1 text-label text-ink-soft hover:text-ink hover:underline hover:decoration-line-strong hover:underline-offset-4">
                {s.title}
              </a>
            </li>
          ))}
        </ul>
      </nav>

      {METHODOLOGY.map((s) => (
        <section key={s.id} className={`space-y-3 text-prose ${TEXT}`} aria-labelledby={s.id}>
          <h2 id={s.id} className="scroll-mt-[calc(var(--banner-h)+var(--header-h)+1rem)] text-section font-semibold text-ink">
            {s.title}
          </h2>
          {s.blocks.map((b, i) => (
            <BlockView key={i} block={b} />
          ))}
          {s.id === "sectors" && <Overrides />}
        </section>
      ))}

      <p className={`max-w-prose border-t border-line pt-4 text-label ${TEXT}`}>
        <Inline text={CLOSING} />
      </p>
    </main>
  );
}

function Overrides() {
  if (SECTOR_OVERRIDES.length === 0) return <p className="max-w-measure text-muted">There are no manual sector overrides at the moment.</p>;
  return (
    <ul className="max-w-measure list-[square] space-y-1 pl-5 marker:text-muted">
      {SECTOR_OVERRIDES.map((o) => (
        <li key={o.ticker}>
          <span className="num font-semibold text-brand">{o.ticker}</span>: {o.sector ?? o.kind}. {o.reason}
        </li>
      ))}
    </ul>
  );
}

function BlockView({ block }: { block: Block }) {
  if (block.kind === "p") {
    return (
      <p className="max-w-measure">
        <Inline text={block.text} />
      </p>
    );
  }
  if (block.kind === "ul") {
    return (
      <div className="max-w-measure space-y-1.5">
        {block.lead && (
          <p>
            <Inline text={block.lead} />
          </p>
        )}
        <ul className="list-[square] space-y-1.5 pl-5 marker:text-muted">
          {block.items.map((item, i) => (
            <li key={i}>
              <Inline text={item} />
            </li>
          ))}
        </ul>
      </div>
    );
  }
  return (
    <div className="space-y-1">
      <FadeScroller>
        <table className="w-full border-collapse bg-paper text-meta">
          <thead>
            <tr className="border-b-2 border-rule text-left text-muted">
              {block.head.map((h) => (
                <th key={h} scope="col" className="px-2 py-1 font-semibold">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {block.rows.map((row, r) => (
              <tr key={r} className="border-b border-line">
                {row.map((cell, c) =>
                  c === 0 ? (
                    <th key={c} scope="row" className="px-2 py-1 text-left font-normal">
                      <Inline text={cell} />
                    </th>
                  ) : (
                    <td key={c} className="px-2 py-1">
                      <Inline text={cell} />
                    </td>
                  ),
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </FadeScroller>
      {block.foot && (
        <p className="text-meta text-muted">
          <Inline text={block.foot} />
        </p>
      )}
    </div>
  );
}

const TOKEN = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))/g;

/** Renders the copy's inline markup: **bold**, `code`, [text](/path). */
function Inline({ text }: { text: string }) {
  const parts: ReactNode[] = text.split(TOKEN).map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      return (
        <strong key={i} className="font-semibold text-ink">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code key={i} className="font-code text-meta">
          {part.slice(1, -1)}
        </code>
      );
    }
    const link = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(part);
    if (link?.[1] && link[2]) {
      return (
        <Link key={i} href={link[2]} className="text-brand underline underline-offset-2">
          {link[1]}
        </Link>
      );
    }
    return part;
  });
  return <>{parts}</>;
}
