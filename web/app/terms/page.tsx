import Link from "next/link";
import { Brand } from "@/components/Shell";

export const metadata = {
  title: "Terms of Use — PulseLine",
  description: "Terms of use, pricing evidence limitations and medical non-diagnosis disclaimer for PulseLine.",
};

export default function TermsPage() {
  return (
    <div className="min-h-screen bg-canvas">
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex h-[64px] max-w-[900px] items-center justify-between px-5">
          <Brand />
          <Link href="/" className="text-[13px] font-medium text-accent hover:text-accent-deep focus-ring">
            ← Back to home
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-[900px] px-5 py-10">
        <article className="rounded-2xl border border-line bg-surface p-6 shadow-card sm:p-8">
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-accent">Policy version 2026-12</p>
          <h1 className="mt-2 font-display text-[28px] font-semibold tracking-[-0.025em] text-ink">
            Terms of Use
          </h1>

          <div className="mt-4 rounded-xl border border-alert/25 bg-alert-soft px-4 py-3 text-[13px] text-alert">
            <strong>Not medical advice.</strong> PulseLine is navigation and cost-transparency software. It does
            not diagnose conditions, prescribe treatment or replace a qualified clinician. For emergencies call{" "}
            <strong>108</strong> or <strong>112</strong> immediately.
          </div>

          <div className="mt-8 space-y-6 text-[14px] leading-relaxed text-ink/90">
            <section>
              <h2 className="font-display text-[17px] font-semibold text-ink">1. Price information &amp; estimates</h2>
              <p className="mt-2 text-muted">
                PulseLine distinguishes between published provider prices, government reference rates
                (CGHS / PM-JAY), and modelled estimates. None of these figures constitute a binding quotation
                or guarantee of final billing. Always confirm inclusions, protocol, contrast usage, and final
                charges directly with the hospital or diagnostic centre before care.
              </p>
            </section>

            <section>
              <h2 className="font-display text-[17px] font-semibold text-ink">2. Directory listings &amp; availability</h2>
              <p className="mt-2 text-muted">
                A facility appearing in the national directory does not imply endorsement, quality ranking,
                published pricing, or live bed/ICU availability. Appointment reminders stored in the Care
                Planner are personal notes — PulseLine does not book appointments directly with providers.
              </p>
            </section>

            <section>
              <h2 className="font-display text-[17px] font-semibold text-ink">3. OCR report reader</h2>
              <p className="mt-2 text-muted">
                Automated text extraction can misread digits, decimal points or units on scanned reports.
                Always verify extracted values against the original document before sharing or acting on them.
              </p>
            </section>

            <section>
              <h2 className="font-display text-[17px] font-semibold text-ink">4. Acceptable use</h2>
              <p className="mt-2 text-muted">
                Do not attempt to bypass authentication, scrape private endpoints, upload unlawful content,
                or impersonate another person. Accounts remain under your responsibility; use a strong
                password and revoke family access whenever no longer needed.
              </p>
            </section>
          </div>

          <div className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5 text-[12.5px] text-muted">
            <Link href="/privacy" className="font-semibold text-accent hover:text-accent-deep">Read Privacy Notice →</Link>
            <Link href="/login" className="font-semibold text-accent hover:text-accent-deep">Sign in →</Link>
          </div>
        </article>
      </main>
    </div>
  );
}
