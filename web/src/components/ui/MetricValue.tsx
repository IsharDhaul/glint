import { formatMetric, type Unit } from "@/lib/format";
import { NOTE_DISPLAY, type CellNote } from "@/lib/notes";
import { InfoMark, NullValue } from "./NullValue";

/**
 * One metric value, display only. Nulls render "—" / "n/m" with their reason; info notes add ⓘ;
 * `pp` changes get ▲/▼ plus pos/neg colour (never colour alone, DESIGN.md).
 */
export function MetricValue({
  def,
  value,
  note,
}: {
  def: { id: string; unit: Unit };
  value: number | boolean | string | null | undefined;
  note?: CellNote | null;
}) {
  if (value === null || value === undefined) return <NullValue note={note} />;
  const text = formatMetric(def, value);
  const info = note && NOTE_DISPLAY[note.code].shown === "info" ? <InfoMark note={note} /> : null;
  if (def.unit === "pp" && typeof value === "number" && text !== "0.0 pp") {
    const up = value > 0;
    return (
      <span className={up ? "text-pos" : "text-neg"}>
        <span aria-hidden>{up ? "▲ " : "▼ "}</span>
        {text}
        {info}
      </span>
    );
  }
  return (
    <span>
      {text}
      {info}
    </span>
  );
}
