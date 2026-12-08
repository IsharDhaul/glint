// Feature flags (WT-61). A feature that is out of the product for now stays in the code and comes
// back with one build-time variable. Next inlines NEXT_PUBLIC_* into the browser bundle only where
// the literal `process.env.NEXT_PUBLIC_…` appears, so the default below spells it out.

type Env = Record<string, string | undefined>;

const BUILD_ENV: Env = {
  NEXT_PUBLIC_GLINT_CALLS: process.env.NEXT_PUBLIC_GLINT_CALLS,
};

/**
 * The call reader (docs/design/DUNE.md D8): on only when NEXT_PUBLIC_GLINT_CALLS=1. Off by
 * default, in mock mode too. Off means no nav entry, no link to it, and /calls is not found.
 */
export function callsEnabled(env: Env = BUILD_ENV): boolean {
  return env.NEXT_PUBLIC_GLINT_CALLS === "1";
}
