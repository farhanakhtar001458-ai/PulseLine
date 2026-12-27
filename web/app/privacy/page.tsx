import Link from "next/link";
import { Brand } from "@/components/Shell";

export const metadata = {
  title: "Privacy Notice — PulseLine",
  description: "How PulseLine collects, stores, protects and deletes your personal and health navigation data.",
};

export default function PrivacyPage() {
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
            Privacy Notice
          </h1>
          <p className="mt-2 text-[13.5px] leading-relaxed text-muted">
            PulseLine is designed with data minimisation and explicit consent in mind (inspired by India&apos;s
            Digital Personal Data Protection framework). Note: this release provides technical privacy controls
            and is not a certified legal compliance claim.
          </p>

          <div className="mt-8 space-y-6 text-[14px] leading-relaxed text-ink/90">
            <section>
              <h2 className="font-display text-[17px] font-semibold text-ink">1. What we collect</h2>
              <ul className="mt-2 list-disc space-y-1.5 pl-5 text-muted">
                <li><strong className="text-ink">Account details:</strong> name, email, optional phone number, preferred language, and a bcrypt-hashed password.</li>
                <li><strong className="text-ink">Optional health profile:</strong> allergies, conditions, medications, height/weight and emergency contacts you choose to enter.</li>
                <li><strong className="text-ink">Reports, plans &amp; chats:</strong> lab files you upload for OCR extraction, healthcare plans/expenses, personal reminders, and saved assistant conversations.</li>
                <li><strong className="text-ink">Audit records:</strong> security events (sign-in, consent updates, family sharing changes) kept for accountability.</li>
              </ul>
            </section>

            <section>
              <h2 className="font-display text-[17px] font-semibold text-ink">2. Consent &amp; optional AI features</h2>
              <p className="mt-2 text-muted">
                Optional AI processing and report analysis are controlled explicitly via your consent toggles
                under <Link href="/app/profile#privacy" className="text-accent underline">Profile → Privacy</Link>.
                Every change is logged as an additive record with policy version <code className="rounded bg-canvas px-1 py-0.5 text-[12px]">2026-12</code>.
                You may withdraw optional AI consent at any time without losing access to cost estimation or the hospital directory.
              </p>
            </section>

            <section>
              <h2 className="font-display text-[17px] font-semibold text-ink">3. Family sharing</h2>
              <p className="mt-2 text-muted">
                Family sharing is strictly read-only, one-directional and controlled per data class
                (reports, plans, appointments). Invitation tokens are single-use, expire after 7 days, and are
                stored only as SHA-256 hashes. Revoking access takes effect on the next request.
              </p>
            </section>

            <section>
              <h2 className="font-display text-[17px] font-semibold text-ink">4. Deleting your account &amp; data</h2>
              <p className="mt-2 text-muted">
                You can permanently delete your account from{" "}
                <Link href="/app/profile#privacy" className="text-accent underline">Profile → Privacy</Link>.
                Deletion removes your plans, expenses, appointments, uploaded reports (including stored file bytes),
                assistant conversations, predictions and health profile, and anonymises any submitted feedback.
                Security audit logs retain only a one-way SHA-256 digest of the account ID.
              </p>
            </section>

            <section>
              <h2 className="font-display text-[17px] font-semibold text-ink">5. Third-party services</h2>
              <p className="mt-2 text-muted">
                When configured by the deployment operator, PulseLine may send prompts to Gemini (AI answers),
                audio to Sarvam (speech), or location queries to Google Maps. Without those keys, PulseLine runs
                offline PaddleOCR, deterministic record-grounded answers, and public Maps directions links.
              </p>
            </section>
          </div>

          <div className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5 text-[12.5px] text-muted">
            <Link href="/terms" className="font-semibold text-accent hover:text-accent-deep">Read Terms of Use →</Link>
            <Link href="/register" className="font-semibold text-accent hover:text-accent-deep">Create account →</Link>
          </div>
        </article>
      </main>
    </div>
  );
}
