// The only place numbers become strings (SPEC §3.3). Step 3 fills in the per-unit formats.

const countFmt = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

/** Company counts in the sieve, histograms and badges: 6,000. */
export function formatCount(n: number): string {
  return countFmt.format(n);
}
