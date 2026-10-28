import { defineConfig, devices } from "@playwright/test";

const port = Number(process.env.PORT ?? 3000);

// E2E runs against mock mode (synthetic JSON in web/mocks), so it needs no API or real build.
export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  use: { baseURL: `http://localhost:${port}`, trace: "on-first-retry" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: `npm run dev`,
    url: `http://localhost:${port}`,
    reuseExistingServer: !process.env.CI,
    env: { NEXT_PUBLIC_GLINT_MOCK: "1", PORT: String(port) },
  },
});
