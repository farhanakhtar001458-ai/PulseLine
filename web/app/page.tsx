import Link from "next/link";
import { Brand } from "@/components/Shell";

export const dynamic = "force-dynamic";

type Quality = {
  dataset_version?: string;
  price_records: number;
  services_with_any_price: number;
  catalog_services: number;
  official_records: number;
  third_party_records: number;
  known_gaps: string[];
};

type DirectoryCities = {
  total_hospitals?: number;
  total_cities?: number;
};

async function loadLandingData(): Promise<{ quality: Quality | null; directory: DirectoryCities | null }> {
  const base = process.env.BACKEND_URL || "http://127.0.0.1:8000";
  const [quality, directory] = await Promise.all([
    fetch(`${base}/api/v1/costs/data-quality`, { cache: "no-store" })
      .then((r) => (r.ok ? (r.json() as Promise<Quality>) : null))
      .catch(() => null),
    fetch(`${base}/api/v1/hospitals/search/cities?limit=1`, { cache: "no-store" })
      .then((r) => (r.ok ? (r.json() as Promise<DirectoryCities>) : null))
      .catch(() => null),
  ]);
  return { quality, directory };
}

const PILLARS = [
  {
    eyebrow: "Cost intelligence",
    title: "Know the price before you go",
    body: "See published provider price lists where available, CGHS / PM-JAY government schedules nationwide, and labelled modelled estimates across 700+ cities.",
    href: "/app/estimator",
    cta: "Open cost estimator",
    icon: <path d="M4 19V9m5 10V5m5 14v-7m5 7V8" strokeLinecap="round" />,
  },
  {
    eyebrow: "Discovery & comparison",
    title: "Search 30,000+ facilities and compare sources",
    body: "Filter by city, state, pincode or speciality, then compare centres side by side with source links, verification dates and directions.",
    href: "/app/directory",
    cta: "Browse hospital directory",
    icon: <path d="M4 6h7v12H4zM13 6h7v12h-7z" />,
  },
  {
    eyebrow: "Bilingual AI assistant",
    title: "Ask in English, Hindi or Hinglish",
    body: "Answers pull directly from PulseLine pricing and directory records — with zero diagnosis, zero prescription, and instant 108/112 escalation for emergencies.",
    href: "/app/assistant",
    cta: "Open assistant",
    icon: <path d="M4 5h16v11H9l-5 4V5Z" />,
  },
  {
    eyebrow: "Reports, plans & family",
    title: "Read lab reports and share care plans safely",
    body: "Offline PaddleOCR extracts values beside printed reference ranges. Track budgets, export CSV/PDF, and grant read-only family access.",
    href: "/app/reports",
    cta: "Open report reader",
    icon: <path d="M6 3h8l4 4v14H6zM14 3v5h4M9 12h6M9 16h4" strokeLinecap="round" />,
  },
];

const EVIDENCE_TIERS = [
  {
    label: "Published provider price",
    badge: "bg-mint-soft text-mint border-mint/25",
    desc: "Direct from a provider's website, rate list or verified quote — URL, protocol and date attached.",
  },
  {
    label: "Government reference rate",
    badge: "bg-info-soft text-info border-info/25",
    desc: "CGHS / PM-JAY schedule rate. A national public benchmark, never treated as a private quote.",
  },
  {
    label: "Modelled estimate",
    badge: "bg-gold-soft text-gold border-gold/25",
    desc: "Schedule × city tier × facility type ±18% when no direct provider quote exists in your city.",
  },
  {
    label: "No price on record",
    badge: "bg-canvas text-muted border-line",
    desc: "Shown openly whenever data is missing — PulseLine never fills a gap with a guess.",
  },
];

const fmt = (n: number) => new Intl.NumberFormat("en-IN").format(n);

export default async function Landing() {
  const { quality, directory } = await loadLandingData();

  const metrics = [
    ["Hospitals listed", directory?.total_hospitals ? fmt(directory.total_hospitals) : "30,292"],
    ["Cities & districts", directory?.total_cities ? fmt(directory.total_cities) : "703"],
    ["Services tracked", quality ? fmt(quality.catalog_services) : "87"],
    ["Published prices", quality ? fmt(quality.price_records) : "—"],
  ];

  return (
    <div className="min-h-screen bg-canvas">
      <header className="sticky top-0 z-40 border-b border-line/80 bg-surface/90 backdrop-blur-xl">
        <div className="mx-auto flex h-[72px] w-full max-w-[1200px] items-center justify-between px-5">
          <Brand />
          <nav aria-label="Primary" className="flex items-center gap-2">
            <Link
              href="/estimator"
              className="hidden rounded-lg px-3 py-2 text-[13.5px] font-medium text-muted transition-colors hover:bg-canvas hover:text-ink md:block focus-ring"
            >
              Quick estimator
            </Link>
            <Link
              href="/login"
              className="rounded-lg px-3.5 py-2 text-[13.5px] font-medium text-muted transition-colors hover:bg-canvas hover:text-ink focus-ring"
            >
              Sign in
            </Link>
            <Link
              href="/register"
              className="inline-flex h-10 items-center rounded-lg bg-accent px-4 text-[13.5px] font-semibold text-white transition-colors hover:bg-accent-deep focus-ring"
            >
              Create account
            </Link>
          </nav>
        </div>
      </header>

      <main className="mx-auto w-full max-w-[1200px] px-5">
        {/* ---------------------------------------------------------------- Hero */}
        <section className="grid gap-10 py-10 md:grid-cols-[1.12fr_0.88fr] md:items-center md:py-16">
          <div className="animate-fade-up">
            <div className="mb-5 inline-flex flex-wrap items-center gap-2 rounded-full border border-line bg-surface px-3.5 py-1.5 text-[11.5px] font-medium text-muted shadow-card">
              <span className="h-1.5 w-1.5 rounded-full bg-mint" aria-hidden />
              <span className="font-semibold text-ink">All-India directory &amp; benchmarks</span>
              <span className="text-line" aria-hidden>|</span>
              <span>Published prices: Bhopal &amp; Nagpur</span>
            </div>

            <h1 className="font-display text-[36px] font-semibold leading-[1.06] tracking-[-0.03em] text-ink sm:text-[52px]">
              India&apos;s evidence-first
              <span className="block text-accent">healthcare cost guide.</span>
            </h1>

            <p className="mt-5 max-w-xl text-[15.5px] leading-relaxed text-muted">
              Know what a scan, blood test or procedure could cost, compare facilities with real source
              links, and read lab reports calmly — in English, Hindi or Hinglish. No invented prices, no
              ranking by cost, no diagnosis.
            </p>

            <div className="mt-7 flex flex-wrap items-center gap-3">
              <Link
                href="/estimator"
                className="inline-flex h-12 items-center gap-2 rounded-xl bg-accent px-5 text-[14.5px] font-semibold text-white transition-colors hover:bg-accent-deep focus-ring"
              >
                Try the cost estimator
                <span aria-hidden>→</span>
              </Link>
              <Link
                href="/app/directory"
                className="inline-flex h-12 items-center rounded-xl border border-line bg-surface px-5 text-[14.5px] font-semibold text-ink transition-colors hover:border-accent/40 hover:bg-mint-soft/50 focus-ring"
              >
                Search hospitals
              </Link>
            </div>

            <dl className="mt-9 grid max-w-xl grid-cols-2 gap-4 border-t border-line pt-5 sm:grid-cols-4">
              {metrics.map(([label, value]) => (
                <div key={label}>
                  <dt className="text-[10.5px] font-semibold uppercase tracking-[0.09em] text-muted">{label}</dt>
                  <dd className="tabular mt-1 font-display text-[22px] font-semibold tracking-[-0.02em] text-ink">
                    {value}
                  </dd>
                </div>
              ))}
            </dl>
          </div>

          {/* Right proof card */}
          <div className="animate-fade-up">
            <div className="rounded-2xl border border-line bg-surface p-5 shadow-card sm:p-6">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="inline-flex items-center gap-1.5 rounded-full bg-accent-soft px-2.5 py-1 text-[10px] font-bold uppercase tracking-[0.1em] text-accent-deep">
                    <span className="h-1.5 w-1.5 rounded-full bg-mint" aria-hidden />
                    Four evidence tiers
                  </p>
                  <h2 className="mt-2.5 font-display text-[19px] font-semibold tracking-[-0.02em] text-ink">
                    Every figure shows its working
                  </h2>
                  <p className="mt-1 text-[12.5px] leading-relaxed text-muted">
                    PulseLine never blends published quotes, government rates and modelled estimates into one
                    unlabelled number.
                  </p>
                </div>
              </div>

              <ul className="mt-5 space-y-2.5">
                {EVIDENCE_TIERS.map((tier) => (
                  <li key={tier.label} className="rounded-xl border border-line bg-canvas/70 px-3.5 py-3">
                    <span
                      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[10.5px] font-semibold ${tier.badge}`}
                    >
                      {tier.label}
                    </span>
                    <p className="mt-1.5 text-[12px] leading-relaxed text-muted">{tier.desc}</p>
                  </li>
                ))}
              </ul>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3 text-[11.5px]">
                <span className="text-muted">
                  Dataset: <span className="font-medium text-ink">{quality?.dataset_version || "india-live"}</span>
                </span>
                <Link href="/app/rates" className="font-semibold text-accent hover:text-accent-deep focus-ring">
                  Explore CGHS / PM-JAY rates →
                </Link>
              </div>
            </div>
          </div>
        </section>

        {/* ---------------------------------------------------------------- Four Pillars */}
        <section className="pb-12">
          <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
            <div>
              <p className="text-[10.5px] font-bold uppercase tracking-[0.16em] text-accent">One workspace</p>
              <h2 className="mt-1 font-display text-[24px] font-semibold tracking-[-0.025em] text-ink sm:text-[28px]">
                Built around the questions patients actually ask
              </h2>
            </div>
            <Link href="/register" className="text-[13px] font-semibold text-accent hover:text-accent-deep focus-ring">
              Free account for plans &amp; reports →
            </Link>
          </div>

          <div className="grid gap-3.5 md:grid-cols-2">
            {PILLARS.map((tool) => (
              <Link
                key={tool.title}
                href={tool.href}
                className="group rounded-2xl border border-line bg-surface p-5 transition-colors hover:border-accent/40 hover:bg-mint-soft/20 focus-ring"
              >
                <div className="flex items-start gap-3.5">
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-mint-soft text-accent-deep">
                    <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.7">
                      {tool.icon}
                    </svg>
                  </span>
                  <div className="min-w-0">
                    <p className="text-[10.5px] font-semibold uppercase tracking-[0.12em] text-muted">{tool.eyebrow}</p>
                    <h3 className="mt-0.5 font-display text-[17px] font-semibold tracking-[-0.015em] text-ink">
                      {tool.title}
                    </h3>
                    <p className="mt-1.5 text-[13px] leading-relaxed text-muted">{tool.body}</p>
                    <span className="mt-3 inline-flex items-center gap-1.5 text-[12.5px] font-semibold text-accent">
                      {tool.cta}
                      <span aria-hidden className="transition-transform group-hover:translate-x-0.5">→</span>
                    </span>
                  </div>
                </div>
              </Link>
            ))}
          </div>
        </section>

        {/* ---------------------------------------------------------------- Safety & honesty */}
        <section className="mb-12 grid gap-4 md:grid-cols-2">
          <div className="rounded-2xl border border-line bg-surface p-5 sm:p-6">
            <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-accent">Safety &amp; integrity</p>
            <h2 className="mt-1.5 font-display text-[21px] font-semibold tracking-[-0.02em] text-ink">
              Rules we refuse to break
            </h2>
            <ul className="mt-4 space-y-2 text-[13px] leading-relaxed text-ink/85">
              {[
                "No diagnosis, prescription or clinical risk score.",
                "No price without a source URL, retrieval date or benchmark label.",
                "No city average built from fewer than 3 distinct providers.",
                "No claim of live bed, ICU or ambulance availability.",
                "Emergencies bypass AI and route straight to 108 / 112.",
              ].map((item) => (
                <li key={item} className="flex gap-2.5 rounded-xl border border-line bg-canvas px-3.5 py-2.5">
                  <svg viewBox="0 0 16 16" className="mt-0.5 h-4 w-4 shrink-0 text-mint" fill="none" stroke="currentColor" strokeWidth={2} aria-hidden>
                    <path d="m3 8.5 3 3 7-7" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                  {item}
                </li>
              ))}
            </ul>
          </div>

          <div className="flex flex-col justify-between rounded-2xl border border-line bg-surface p-5 sm:p-6">
            <div>
              <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-muted">Known limits today</p>
              <h2 className="mt-1.5 font-display text-[21px] font-semibold tracking-[-0.02em] text-ink">
                Honest about what is still growing
              </h2>
              <p className="mt-2 text-[13px] leading-relaxed text-muted">
                The national directory and CGHS/PM-JAY benchmarks cover India. Verified provider price lists
                expand city by city — currently Bhopal and Nagpur — and our ML cost model stays gated until
                300+ verified records exist.
              </p>
              <ul className="mt-4 space-y-2 text-[12px] leading-relaxed text-muted">
                {(quality?.known_gaps || [
                  "Procedure package prices are not published by most providers researched.",
                  "Pathology coverage is limited to verified provider rate lists.",
                  "Directory coordinates are approximate locality centroids until surveyed.",
                ]).map((gap) => (
                  <li key={gap} className="flex gap-2">
                    <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-gold" aria-hidden />
                    {gap}
                  </li>
                ))}
              </ul>
            </div>
            <div className="mt-5 rounded-xl border border-alert/25 bg-alert-soft px-4 py-3 text-[12.5px] text-alert">
              <strong>Medical emergency?</strong> Do not compare prices — call{" "}
              <a href="tel:108" className="underline font-semibold">108</a> or{" "}
              <a href="tel:112" className="underline font-semibold">112</a> immediately.
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-line bg-surface py-8">
        <div className="mx-auto flex w-full max-w-[1200px] flex-wrap items-center justify-between gap-4 px-5 text-[12px] text-muted">
          <div>
            <p className="font-semibold text-ink">PulseLine</p>
            <p className="mt-0.5">© 2026 PulseLine · Navigation &amp; cost transparency only, not medical advice.</p>
          </div>
          <nav aria-label="Footer" className="flex flex-wrap items-center gap-4">
            <Link href="/estimator" className="hover:text-ink focus-ring">Estimator</Link>
            <Link href="/app/directory" className="hover:text-ink focus-ring">Directory</Link>
            <Link href="/app/rates" className="hover:text-ink focus-ring">CGHS / PM-JAY</Link>
            <Link href="/privacy" className="hover:text-ink focus-ring">Privacy</Link>
            <Link href="/terms" className="hover:text-ink focus-ring">Terms</Link>
            <span className="font-medium text-alert">Emergency: 108 · 112 · Tele-MANAS 14416</span>
          </nav>
        </div>
      </footer>
    </div>
  );
}
