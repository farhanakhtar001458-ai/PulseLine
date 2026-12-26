import type { Metadata, Viewport } from "next";
import "@fontsource-variable/inter/index.css";
import "@fontsource/noto-sans-devanagari/400.css";
import "@fontsource/noto-sans-devanagari/500.css";
import "@fontsource/noto-sans-devanagari/600.css";
import "@fontsource/noto-sans-devanagari/700.css";
import "highlight.js/styles/github.css";
import "./globals.css";
import { AuthProvider } from "@/lib/auth";
import { LangProvider } from "@/lib/i18n";

export const metadata: Metadata = {
  title: "PulseLine — Evidence-First Healthcare Cost & Care Navigator",
  description:
    "Check attributable hospital and diagnostic prices, CGHS/PM-JAY benchmarks, 30,292+ facilities across 703 Indian cities, lab report reading aids, and Hindi/English/Hinglish care guidance.",
  robots: { index: true, follow: true },
};

export const viewport: Viewport = {
  themeColor: "#F6F9F8",
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  // Android: shrink the layout viewport with the on-screen keyboard so the composer stays put.
  interactiveWidget: "resizes-content",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">
        <LangProvider>
          <AuthProvider>{children}</AuthProvider>
        </LangProvider>
      </body>
    </html>
  );
}
