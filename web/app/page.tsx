import Link from "next/link";
import { Brand } from "@/components/Shell";

export const dynamic = "force-dynamic";

type Quality = {
  price_records: number;
  services_with_any_price: number;
  catalog_services: number;
  official_records: number;
  third_party_records: number;
  known_gaps: string[];
};

async function loadQuality(): Promise<Quality | null> {
  const base = process.env.BACKEND_URL || "http://127.0.0.1:8000";
  try {
    const response = await fetch(`${base}/api/v1/costs/data-quality`, { cache: "no-store" });
    if (!response.ok) return null;
    return (await response.json()) as Quality;
  } catch {
    return null;
  }
}

const pillars = [
  {
    title: "See the price before the bill",
    body: "Pick MRI, CT, ultrasound, a blood test or a procedure. PulseLine returns a range built from published provider prices — never an invented number.",
    href: "/app/estimator",
    cta: "Open the estimator",
  },
  {
    title: "Compare what clinics actually publish",
    body: "Official website price, discounted list price, third-party listing — each is labelled, dated and linked to its source so you can verify it yourself.",
    href: "/app/compare",
    cta: "Compare providers",
  },
  {
    title: "Ask in Hindi, English or Hinglish",
    body: "The assistant answers from a curated knowledge base with source references. It refuses to diagnose, prescribe, or guess a price.",
    href: "/app/assistant",
    cta: "Talk to the assistant",
  },
  {
    title: "Read a report without the panic",
    body: "Upload a lab PDF, see extracted values beside their printed reference ranges, and get a plain-language explanation in English or Hindi.",
    href: "/app/reports",
    cta: "Open report reader",
  },
];

export default async function Landing() {
  const quality = await loadQuality();

  return (
    <div className="paper min-h-screen bg-canvas">
      <header className="mx-auto flex h-16 w-full max-w-[1180px] items-center justify-between px-5">
        <Brand />
        <nav className="flex items-center gap-2">
          <Link href="/login" className="rounded-lg px-3 py-2 text-sm text-muted hover:text-ink">
            Sign in
          </Link>
          <Link
            href="/register"
            className="rounded-lg bg-ink px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-black"
          >
            Create account
          </Link>
        </nav>
      </header>

      <main className="mx-auto w-full max-w-[1180px] px-5">
        <section className="grid gap-10 py-12 md:grid-cols-[1.15fr_0.85fr] md:items-center md:py-20">
          <div className="animate-fade-up">
            <div className="mb-5 inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3 py-1 text-[12px] text-muted">
              <span className="h-1.5 w-1.5 rounded-full bg-accent" />
              Bhopal · Madhya Pradesh · launch city
            </div>
            <h1 className="font-display text-[42px] leading-[1.06] tracking-[-0.02em] text-ink sm:text-[56px]">
              Know what care
              <br />
              will cost — before
              <br />
              you book it.
            </h1>
            <p className="mt-5 max-w-xl text-[15.5px] leading-relaxed text-muted">
              PulseLine turns publicly published hospital and diagnostic price lists into a range you can
              check, with the source, the date and the exact scan protocol attached. No invented prices, no
              fake ratings, no diagnostic claims.
            </p>
            <div className="mt-7 flex flex-wrap items-center gap-3">
              <Link
                href="/app/estimator"
                className="inline-flex h-11 items-center rounded-lg bg-accent px-5 text-sm font-medium text-white transition-colors hover:bg-accent-deep"
              >
                Estimate an MRI in Bhopal
              </Link>
              <Link
                href="/register"
                className="inline-flex h-11 items-center rounded-lg border border-line bg-surface px-5 text-sm font-medium text-ink hover:bg-canvas"
              >
                Create a free account
              </Link>
            </div>
            <dl className="mt-10 grid max-w-lg grid-cols-3 gap-4 border-t border-line pt-5">
              {[
                ["Price records", quality ? String(quality.price_records) : "—"],
                ["Tests & procedures", quality ? String(quality.catalog_services) : "—"],
                ["From official sites", quality ? String(quality.official_records) : "—"],
              ].map(([label, value]) => (
                <div key={label}>
                  <dt className="text-[11px] uppercase tracking-[0.1em] text-muted">{label}</dt>
                  <dd className="tabular mt-1 font-display text-2xl text-ink">{value}</dd>
                </div>
              ))}
            </dl>
          </div>

          <div className="relative animate-fade-up">
            <div className="rounded-2xl border border-line bg-surface p-5 shadow-lift">
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">
                    Verified sample · MRI Brain Plain
                  </p>
                  <p className="mt-2 font-display text-[34px] leading-none text-ink">
                    ₹4,098<span className="text-lg text-muted"> – ₹6,000</span>
                  </p>
                </div>
                <span className="rounded-full border border-gold/25 bg-gold-soft px-2 py-0.5 text-[11px] font-medium text-[#6b5312]">
                  Medium confidence
                </span>
              </div>

              <div className="mt-5 space-y-2">
                {[
                  ["Choice Pathlab", "₹4,098", "own website · discounted list"],
                  ["Mediscan Centre", "₹6,000", "directory listing"],
                  ["Sanket MRI Centre", "₹6,000", "directory listing"],
                ].map(([name, price, source]) => (
                  <div key={name} className="flex items-center justify-between rounded-lg border border-line bg-canvas/60 px-3 py-2">
                    <div>
                      <p className="text-[13px] font-medium text-ink">{name}</p>
                      <p className="text-[11px] text-muted">{source}</p>
                    </div>
                    <p className="tabular text-[13px] font-medium text-ink">{price}</p>
                  </div>
                ))}
              </div>

              <p className="mt-4 border-t border-line pt-3 text-[11.5px] leading-relaxed text-muted">
                Illustrative row built live from the PulseLine dataset. Ranges require at least three
                attributable provider prices; otherwise PulseLine says the evidence is insufficient.
              </p>
            </div>
            <p className="mt-3 text-center text-[11px] text-muted">
              Data collected 20 Dec 2026 · sources: choicepathlab.com, medifee.com
            </p>
          </div>
        </section>

        <section className="grid gap-4 pb-14 md:grid-cols-2">
          {pillars.map((pillar) => (
            <div key={pillar.title} className="group rounded-xl border border-line bg-surface p-6 transition-shadow hover:shadow-card">
              <h2 className="font-display text-xl tracking-[-0.01em] text-ink">{pillar.title}</h2>
              <p className="mt-2 text-[13.5px] leading-relaxed text-muted">{pillar.body}</p>
              <Link href={pillar.href} className="mt-4 inline-flex items-center gap-1.5 text-[13px] font-medium text-accent">
                {pillar.cta}
                <span aria-hidden className="transition-transform group-hover:translate-x-0.5">→</span>
              </Link>
            </div>
          ))}
        </section>

        <section className="mb-16 rounded-xl border border-line bg-surface">
          <div className="grid gap-8 p-6 md:grid-cols-[1fr_1fr] md:p-8">
            <div>
              <h2 className="font-display text-2xl tracking-[-0.01em]">What this platform will not do</h2>
              <ul className="mt-4 space-y-2.5 text-[13.5px] leading-relaxed text-muted">
                <li>It will not diagnose you, name a disease as yours, or tell you which medicine to take.</li>
                <li>It will not show a price without a source URL, retrieval date and verification status.</li>
                <li>It will not present one clinic&apos;s rate as the city average, or claim live bed availability.</li>
                <li>It will not invent doctors, ratings or reviews while none are verified.</li>
              </ul>
            </div>
            <div className="rounded-lg border border-line bg-canvas/70 p-5">
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">
                Known gaps in this release
              </p>
              <ul className="mt-3 space-y-2 text-[12.5px] leading-relaxed text-muted">
                {(quality?.known_gaps || [
                  "Procedure package prices are not published by the providers researched.",
                  "Pathology coverage is one provider's list, so city ranges are marked insufficient.",
                  "Provider coordinates are approximate locality centroids.",
                ]).map((gap) => (
                  <li key={gap} className="flex gap-2">
                    <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-gold" />
                    {gap}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </section>

        <section className="mb-16 rounded-2xl bg-accent px-6 py-10 text-white md:px-10">
          <div className="flex flex-wrap items-end justify-between gap-6">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-white/60">
                Built for Bhopal first
              </p>
              <h2 className="mt-2 max-w-xl font-display text-3xl leading-tight">
                A healthcare cost layer that shows its working.
              </h2>
              <p className="mt-3 max-w-xl text-sm leading-relaxed text-white/75">
                Add a city by adding attributable price records — the estimator, comparison and assistant all
                read from the same verified dataset.
              </p>
            </div>
            <Link href="/register" className="inline-flex h-11 items-center rounded-lg bg-white px-5 text-sm font-medium text-accent-deep">
              Get started
            </Link>
          </div>
        </section>
      </main>

      <footer className="border-t border-line py-8">
        <div className="mx-auto flex w-full max-w-[1180px] flex-wrap items-center justify-between gap-4 px-5 text-[11.5px] text-muted">
          <span>© 2026 PulseLine · Bhopal, Madhya Pradesh</span>
          <span>Emergency: 108 · 112 · Tele-MANAS 14416</span>
        </div>
      </footer>
    </div>
  );
}
