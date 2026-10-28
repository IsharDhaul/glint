export const DEFAULT_API_URL = "http://localhost:8000";

export function apiBaseUrl(env: Record<string, string | undefined> = process.env): string {
  return (env.NEXT_PUBLIC_GLINT_API_URL || DEFAULT_API_URL).replace(/\/+$/, "");
}

export function isMockMode(env: Record<string, string | undefined> = process.env): boolean {
  return env.NEXT_PUBLIC_GLINT_MOCK === "1";
}
