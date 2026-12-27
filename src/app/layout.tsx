import type { Metadata } from "next";
import manifest from "../../package.json";
import "./globals.css";
import { MainNav } from "@/components/layout/main-nav";
import { AppPreferencesProvider } from "@/components/settings/app-preferences-provider";
import { buildPreferenceBootstrapScript } from "@/lib/preference-bootstrap";

export const metadata: Metadata = {
  other: { "anti-fomo-version": manifest.version },
  title: "Anti-FOMO",
  description:
    "A shared workspace for sales, presales and delivery teams to qualify opportunities, review bids and track commitments through acceptance.",
  metadataBase: new URL("https://github.com/ChrisChen667788/antifomo"),
  openGraph: {
    title: "Anti-FOMO",
    description:
      "A shared workspace for sales, presales and delivery teams to qualify opportunities, review bids and track commitments through acceptance.",
    images: [
      "https://raw.githubusercontent.com/ChrisChen667788/antifomo/main/public/github-social-preview.png",
    ],
  },
  twitter: {
    card: "summary_large_image",
    title: "Anti-FOMO",
    description:
      "A shared workspace for sales, presales and delivery teams to qualify opportunities, review bids and track commitments through acceptance.",
    images: [
      "https://raw.githubusercontent.com/ChrisChen667788/antifomo/main/public/github-social-preview.png",
    ],
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: buildPreferenceBootstrapScript() }} />
      </head>
      <body className="min-h-screen antialiased">
        <AppPreferencesProvider>
          <MainNav />
          {children}
        </AppPreferencesProvider>
      </body>
    </html>
  );
}
