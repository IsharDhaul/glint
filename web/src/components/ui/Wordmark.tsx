/**
 * The brand is the word itself (HANDOFF.md §1): "Glint" in Cormorant Garamond Bold, ink colour.
 * There is no logo mark. `size` picks the top bar, footer or a display setting.
 */
const SIZE = { bar: "text-wordmark", footer: "text-title", display: "text-hero" } as const;

export function Wordmark({ size = "bar", on = "page", className = "" }: { size?: keyof typeof SIZE; /** "band": on the top bar, which keeps its own ink in both themes. */ on?: "page" | "band"; className?: string }) {
  return <span className={`font-wordmark leading-none font-bold ${on === "band" ? "text-band-ink" : "text-ink"} ${SIZE[size]} ${className}`}>Glint</span>;
}
