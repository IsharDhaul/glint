import { useId, type CSSProperties, type ReactNode } from "react";
import { type Call, crowding, type EvidenceSpan, type Feature, FEATURE_LABEL, layout, type Question, spanPosition } from "@/lib/calls";
import { formatCount } from "@/lib/format";

const pct = (v: number) => `${v * 100}%`;

/** One row of the chart: a label, then a track that shares the call's word axis. */
function Row({ label, sub, children, tall = false }: { label: ReactNode; sub?: ReactNode; children: ReactNode; tall?: boolean }) {
  return (
    <>
      <div className={`min-w-0 text-meta ${tall ? "self-end pb-1" : "self-center"}`}>
        <span className="block truncate text-ink-soft">{label}</span>
        {sub && <span className="block truncate text-muted">{sub}</span>}
      </div>
      <div className={`relative min-w-0 ${tall ? "h-28" : "h-5"}`}>
        {children}
        {/* Where the questions start. */}
        <span aria-hidden className="absolute inset-y-0 left-(--qa) w-px bg-line-strong" />
      </div>
    </>
  );
}

/**
 * The call drawn along its own length (HANDOFF.md §5): fog where management's marked words fall,
 * the questions, and one lane per speaker. The horizontal axis is words spoken, so a long answer
 * is wide. Each wisp is one marked word at the place it was said; wisps that crowd together pile
 * into thicker fog. No number is computed here: the rates beside the chart come from the read.
 * The chart is a picture of the transcript below it, which is the accessible version; the
 * figure's caption says what the picture shows.
 */
export function FogChart({ call, spans, feature, questions }: { call: Call; spans: readonly EvidenceSpan[]; feature: Feature; questions: readonly Question[] }) {
  const blur = useId();
  const caption = useId();
  const where = layout(call.segments);
  const positions = spans.map((s) => spanPosition(s, call.segments, where)).filter((p): p is number => p !== null);
  const crowd = crowding(positions);
  const firstQa = call.segments.find((s) => s.section === "qa");
  const qa = firstQa ? where.get(firstQa.order)!.start : 1;
  const speakers = call.participants.filter((p) => p.side !== "operator");
  const name = FEATURE_LABEL[feature].toLowerCase();

  return (
    <figure aria-labelledby={caption} data-fog={feature} data-wisps={positions.length}>
      <div style={{ "--qa": pct(qa) } as CSSProperties} className="grid grid-cols-[5.5rem_minmax(0,1fr)] items-stretch gap-x-3 gap-y-1 sm:grid-cols-[11rem_minmax(0,1fr)]">
        <Row tall label={`${FEATURE_LABEL[feature]} fog`} sub={`${formatCount(positions.length)} ${positions.length === 1 ? "word" : "words"}`}>
          <svg aria-hidden viewBox="0 0 1000 100" preserveAspectRatio="none" className="absolute inset-0 size-full text-ink">
            <defs>
              <filter id={blur} x="-20%" y="-60%" width="140%" height="220%">
                <feGaussianBlur stdDeviation="14 9" />
              </filter>
            </defs>
            <g filter={`url(#${blur})`} fill="currentColor">
              {positions.map((p, i) => (
                <ellipse key={i} cx={p * 1000} cy={92 - 12 * crowd[i]!} rx={46} ry={30 + 18 * crowd[i]!} fillOpacity={0.34} />
              ))}
            </g>
          </svg>
          {/* One tick per marked word, so the count can be checked by eye. */}
          {positions.map((p, i) => (
            <span key={i} aria-hidden style={{ left: pct(p) }} className="absolute bottom-0 h-2 w-0.5 -translate-x-1/2 rounded-full bg-brand" />
          ))}
          <span aria-hidden className="absolute inset-x-0 bottom-0 h-px bg-line-strong" />
        </Row>

        <Row label="Questions">
          {questions.map((q) => (
            <span
              key={q.order}
              aria-hidden
              style={{ left: pct(where.get(q.order)!.start) }}
              className="num absolute top-0.5 inline-flex h-4 min-w-4 -translate-x-1/2 items-center justify-center rounded-full bg-raised px-1 text-meta text-ink ring-1 ring-line-strong"
            >
              {q.number}
            </span>
          ))}
        </Row>

        {speakers.map((p) => (
          <Row key={p.name} label={p.name} sub={p.role}>
            {call.segments
              .filter((s) => s.speaker === p.name)
              .map((s) => {
                const box = where.get(s.order)!;
                return (
                  <span
                    key={s.order}
                    aria-hidden
                    style={{ left: pct(box.start), width: `max(2px, ${pct(box.width)})` }}
                    className={`absolute inset-y-1 rounded-control ${p.side === "management" ? "bg-ink-soft" : "bg-muted/60"}`}
                  />
                );
              })}
          </Row>
        ))}

        <div />
        <div className="relative h-5 text-meta text-muted">
          <span className="absolute left-0">Prepared remarks</span>
          <span style={{ left: pct(qa) }} className="absolute pl-1.5">
            Questions and answers
          </span>
        </div>
      </div>
      <figcaption id={caption} className="mt-3 max-w-160 text-meta text-muted">
        The call from left to right, by words spoken. Each gold tick is one {name} word from management, where it was said; fog thickens where they crowd.
        Light bars are management speaking, dim bars are analysts. The transcript below marks the same words.
      </figcaption>
    </figure>
  );
}
