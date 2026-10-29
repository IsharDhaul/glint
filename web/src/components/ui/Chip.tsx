import type { ReactNode } from "react";

type Tone = "neutral" | "accent" | "warn";

const TONES: Record<Tone, string> = {
  neutral: "border-line-strong bg-surface-2 text-text",
  accent: "border-accent/60 bg-accent/10 text-accent",
  warn: "border-warn/60 bg-warn/10 text-warn",
};

/** Compact label: universe rules, sectors, tiers. Pass `onRemove` for a removable chip. */
export function Chip({
  children,
  tone = "neutral",
  onRemove,
  removeLabel,
}: {
  children: ReactNode;
  tone?: Tone;
  onRemove?: () => void;
  removeLabel?: string;
}) {
  return (
    <span
      className={`inline-flex h-6 items-center gap-1 rounded-full border px-2.5 text-xs whitespace-nowrap ${TONES[tone]}`}
    >
      {children}
      {onRemove && (
        <button
          type="button"
          onClick={onRemove}
          aria-label={removeLabel ?? "Remove"}
          className="-mr-1 inline-flex size-4 items-center justify-center rounded-full opacity-70 hover:opacity-100"
        >
          <span aria-hidden>✕</span>
        </button>
      )}
    </span>
  );
}

/** Small count/status badge used in tables (flag count, coverage). */
export function Badge({ children, tone = "neutral", title }: { children: ReactNode; tone?: Tone; title?: string }) {
  return (
    <span
      title={title}
      className={`num inline-flex h-5 min-w-5 items-center justify-center rounded border px-1.5 text-[11px] font-medium ${TONES[tone]}`}
    >
      {children}
    </span>
  );
}
