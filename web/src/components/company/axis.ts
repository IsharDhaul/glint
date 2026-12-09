// Labels for the price chart's time axis (PricePanes). The chart library's own labels give a
// tick that falls inside a month as a bare day number ("2"), which reads as nothing beside "Jun"
// and "Aug". Here a day always carries its month. Pure: no chart, no locale, no clock.

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"] as const;

/** What a tick marks: the first bar of a year, the first of a month, or a day inside a month. */
export type TickKind = "year" | "month" | "day";

/** A calendar day as the chart hands it over: an ISO date, or its year, month and day. */
export type TickTime = string | { year: number; month: number; day: number } | number;

/**
 * "2026" for a year, "Jun" for a month, "2 Jul" for a day. Null when the time is not a calendar
 * day (the chart then uses its own label), so this never guesses. At most six characters: the
 * chart asks for eight or fewer, or neighbouring labels collide.
 */
export function tickText(time: TickTime, kind: TickKind): string | null {
  const day = typeof time === "string" ? parse(time) : typeof time === "number" ? null : time;
  if (!day) return null;
  const month = MONTHS[day.month - 1];
  if (!month) return null;
  if (kind === "year") return String(day.year);
  if (kind === "month") return month;
  return `${String(day.day)} ${month}`;
}

function parse(iso: string): { year: number; month: number; day: number } | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  return m ? { year: Number(m[1]), month: Number(m[2]), day: Number(m[3]) } : null;
}
