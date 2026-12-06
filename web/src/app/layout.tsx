import type { Metadata } from "next";
import type { ReactNode } from "react";
import "@fontsource/atkinson-hyperlegible-next/400.css";
import "@fontsource/atkinson-hyperlegible-next/500.css";
import "@fontsource/atkinson-hyperlegible-next/600.css";
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource-variable/fraunces/opsz.css";
import "@fontsource/cormorant-garamond/700.css";
import { InlineScript } from "@/components/InlineScript";
import { AppFooter, TopBar } from "@/components/layout/TopBar";
import { SyntheticBanner } from "@/components/SyntheticBanner";
import { SyntheticBuildBanner } from "@/components/SyntheticBuildBanner";
import { isMockMode } from "@/lib/api/config";
import { PREFS_SCRIPT } from "@/lib/prefs";
import "./globals.css";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "Glint",
  description: "Your personal agentic hedge fund. Runs on paper money. Educational tool. Not investment advice.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html
      lang="en"
      data-density="compact"
      data-theme="night"
      // PREFS_SCRIPT rewrites data-density and data-theme before hydration.
      suppressHydrationWarning
    >
      <head>
        <InlineScript html={PREFS_SCRIPT} />
      </head>
      <body className="flex min-h-dvh flex-col antialiased">
        {isMockMode() && <SyntheticBanner />}
        <Providers>
          {!isMockMode() && <SyntheticBuildBanner />}
          <TopBar />
          <div className="min-w-0 flex-1">{children}</div>
          <AppFooter />
        </Providers>
      </body>
    </html>
  );
}
