import type { Metadata, Viewport } from "next";

export const metadata: Metadata = {
  title: "Cost estimator — PulseLine",
  description:
    "Mobile cost estimator for imaging and lab tests. Every amount comes from PulseLine's live price API, with the source attached.",
};

export const viewport: Viewport = {
  themeColor: "#E4F4F2",
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default function EstimatorLayout({ children }: { children: React.ReactNode }) {
  return children;
}
