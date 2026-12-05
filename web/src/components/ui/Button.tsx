import type { ButtonHTMLAttributes } from "react";

type Variant = "primary" | "secondary" | "ghost";

const VARIANTS: Record<Variant, string> = {
  // Almanac's two controls: an ink fill, and a hairline outline in ink. Both Plex Sans 500.
  primary: "border border-brand bg-brand text-on-brand hover:bg-brand/90 active:bg-ink",
  secondary: "border border-line-strong bg-paper text-ink hover:border-ink active:bg-dune",
  ghost: "text-ink-soft hover:bg-dune/50 hover:text-ink active:bg-dune",
};

/** The button look, for a link that leads somewhere (a `<Link>` styled as a control). */
export function buttonClass(variant: Variant = "secondary", className = ""): string {
  return `inline-flex h-ctl items-center gap-1.5 rounded-control px-3 text-label font-medium whitespace-nowrap transition-colors duration-150 ease-out disabled:cursor-not-allowed disabled:opacity-50 ${VARIANTS[variant]} ${className}`;
}

export function Button({
  variant = "secondary",
  className = "",
  type = "button",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      type={type}
      className={buttonClass(variant, className)}
      {...props}
    />
  );
}

/** Square icon-only button. `label` is required so it is never unnamed for screen readers. */
export function IconButton({
  label,
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={`inline-flex size-ctl items-center justify-center rounded-control text-muted transition-colors duration-150 ease-out hover:bg-dune hover:text-ink-soft ${className}`}
      {...props}
    />
  );
}
