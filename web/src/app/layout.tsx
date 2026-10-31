import type { Metadata } from "next";
import type { ReactNode } from "react";
import { GeistMono } from "geist/font/mono";
import { GeistSans } from "geist/font/sans";
import { InlineScript } from "@/components/InlineScript";
import { AppFooter, AppHeader } from "@/components/layout/AppHeader";
import { SyntheticBanner } from "@/components/SyntheticBanner";
import { SyntheticBuildBanner } from "@/components/SyntheticBuildBanner";
import { isMockMode } from "@/lib/api/config";
import { PREFS_SCRIPT } from "@/lib/prefs";
import "./globals.css";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "Glint",
  description: "Fundamentals-first US stock screener. Educational tool. Not investment advice.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html
      lang="en"
      data-theme="dark"
      data-density="compact"
      className={`${GeistSans.variable} ${GeistMono.variable}`}
      // PREFS_SCRIPT rewrites data-theme / data-density before hydration.
      suppressHydrationWarning
    >
      <head>
        <InlineScript html={PREFS_SCRIPT} />
      </head>
      <body className="flex min-h-screen flex-col font-sans antialiased">
        {isMockMode() && <SyntheticBanner />}
        <Providers>
          {!isMockMode() && <SyntheticBuildBanner />}
          <AppHeader />
          <div className="flex-1">{children}</div>
          <AppFooter />
        </Providers>
      </body>
    </html>
  );
}
