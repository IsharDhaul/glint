import { ANSWER_LABEL, type Call, type EvidenceSpan, type Question, runs } from "@/lib/calls";

/** The transcript, turn by turn, with one lexicon's words marked. Marks are the read's evidence spans, verbatim. */
export function Transcript({ call, spans, questions }: { call: Call; spans: readonly EvidenceSpan[]; questions: readonly Question[] }) {
  const who = new Map(call.participants.map((p) => [p.name, p]));
  const bySegment = new Map<number, EvidenceSpan[]>();
  for (const s of spans) bySegment.set(s.segment_order, [...(bySegment.get(s.segment_order) ?? []), s]);
  const question = new Map(questions.map((q) => [q.order, q]));
  const firstQa = call.segments.find((s) => s.section === "qa")?.order;

  return (
    <ol className="space-y-5">
      {call.segments.map((s) => {
        const p = who.get(s.speaker);
        const q = question.get(s.order);
        const operator = p?.side === "operator";
        return (
          <li key={s.order}>
            {s.order === firstQa && <h3 className="mb-4 border-t border-line pt-5 font-display text-title font-medium text-ink">Questions and answers</h3>}
            <article id={`turn-${s.order}`} tabIndex={-1} className={`grid gap-x-5 gap-y-1 sm:grid-cols-[11rem_minmax(0,1fr)] ${operator ? "text-muted" : ""}`}>
              <header className="text-meta">
                <p className={operator ? "text-muted" : "font-semibold text-ink"}>{s.speaker}</p>
                {p && !operator && <p className="text-muted">{p.role}</p>}
                {q && (
                  <p className="mt-1 text-ink-soft">
                    Question <span className="num">{q.number}</span>
                    {q.label && <>: {ANSWER_LABEL[q.label].toLowerCase()}</>}
                  </p>
                )}
              </header>
              <p className={`max-w-160 ${operator ? "text-label" : "text-prose text-ink-soft"}`}>
                {runs(s.text, bySegment.get(s.order) ?? []).map((r, i) =>
                  r.mark ? (
                    <mark key={i} className="rounded-control bg-raised px-0.5 text-ink shadow-[inset_0_-2px_0_var(--brand)]">
                      {r.text}
                    </mark>
                  ) : (
                    r.text
                  ),
                )}
              </p>
            </article>
          </li>
        );
      })}
    </ol>
  );
}
