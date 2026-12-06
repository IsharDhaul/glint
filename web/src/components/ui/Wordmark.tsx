/**
 * The brand is the word itself (HANDOFF.md §1): "Glint" in Cormorant Garamond Bold, ink colour.
 * There is no logo mark. `size` picks the top bar, footer or a display setting.
 */
const SIZE = { bar: "text-wordmark", footer: "text-title", display: "text-hero" } as const;

export function Wordmark({ size = "bar", className = "" }: { size?: keyof typeof SIZE; className?: string }) {
  return <span className={`font-wordmark leading-none font-bold text-ink ${SIZE[size]} ${className}`}>Glint</span>;
}
