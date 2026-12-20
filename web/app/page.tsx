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

const tools = [
  {
    title: "Know the price first",
    body: "Pick MRI, CT, ultrasound, a blood test or a procedure. Get a range built from published provider prices — never an invented number.",
    href: "/app/estimator",
    cta: "Open estimator",
    tone: "from-indigo-500 to-violet-500",
    icon: <path d="M4 19V9m5 10V5m5 14v-7m5 7V8" strokeLinecap="round" />,
  },
  {
    title: "Compare the source",
    body: "Official website, discounted list, third-party directory — each price is labelled, dated and linked so you can check it yourself.",
    href: "/app/compare",
    cta: "Compare providers",
    tone: "from-sky-500 to-cyan-500",
    icon: <path d="M4 6h7v12H4zM13 6h7v12h-7z" />,
  },
  {
    title: "Ask in your language",
    body: "The assistant answers in Hindi, English or Hinglish from PulseLine records. It refuses to diagnose, prescribe or guess a price.",
    href: "/app/assistant",
    cta: "Talk to the assistant",
    tone: "from-fuchsia-500 to-pink-500",
    icon: <path d="M4 5h16v11H9l-5 4V5Z" />,
  },
  {
    title: "Read the report calmly",
    body: "Upload a lab PDF, see extracted values beside their printed reference ranges, and get a plain-language explanation.",
    href: "/app/reports",
    cta: "Open report reader",
    tone: "from-emerald-500 to-teal-500",
    icon: <path d="M6 3h8l4 4v14H6zM14 3v5h4M9 12h6M9 16h4" strokeLinecap="round" />,
  },
];

const samples = [
  ["Choice Pathlab", "₹4,098", "own website · discounted list"],
  ["Mediscan Centre", "₹6,000", "directory listing"],
  ["Sanket MRI Centre", "₹6,000", "directory listing"],
];

export default async function Landing() {
  const quality = await loadQuality();

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-40 border-b border-line/70 bg-canvas/80 backdrop-blur-xl">
        <div className="mx-auto flex h-[72px] w-full max-w-[1200px] items-center justify-between px-5">
          <Brand />
          <nav className="flex items-center gap-2">
            <Link href="/login" className="hidden rounded-xl px-4 py-2.5 text-sm font-semibold text-muted hover:bg-white hover:text-ink sm:block">
              Sign in
            </Link>
            <Link
              href="/register"
              className="inline-flex h-11 items-center rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-5 text-sm font-semibold text-white shadow-[0_10px_24px_-14px_rgba(79,70,229,0.85)] transition-all hover:from-indigo-500 hover:to-violet-500 active:scale-[0.985]"
            >
              Create account
            </Link>
          </nav>
        </div>
      </header>

      <main className="mx-auto w-full max-w-[1200px] px-5">
        <section className="grid gap-10 py-10 md:grid-cols-[1.1fr_0.9fr] md:items-center md:py-16">
          <div className="animate-fade-up">
            <div className="mb-5 inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3.5 py-1.5 text-[11px] font-semibold text-muted shadow-card">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
              Bhopal · launch city
              <span className="text-line">|</span>
              Verified price records
            </div>
            <h1 className="font-display text-[42px] font-bold leading-[1.03] tracking-[-0.05em] text-ink sm:text-[60px]">
              Healthcare costs,
              <span className="block bg-gradient-to-r from-indigo-600 via-violet-600 to-fuchsia-500 bg-clip-text text-transparent">
                without the surprise.
              </span>
            </h1>
            <p className="mt-5 max-w-xl text-[15.5px] leading-relaxed text-muted">
              PulseLine turns publicly published hospital and diagnostic price lists into a range you can
              check — with the provider, protocol, date and source attached. No invented prices, no fake
              ratings, no diagnostic claims.
            </p>
            <div className="mt-7 flex flex-wrap items-center gap-3">
              <Link
                href="/app/estimator"
                className="inline-flex h-12 items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-5 text-[14.5px] font-semibold text-white shadow-[0_16px_32px_-18px_rgba(79,70,229,0.9)] transition-all hover:from-indigo-500 hover:to-violet-500 active:scale-[0.985]"
              >
                Estimate a cost in Bhopal
                <span aria-hidden>→</span>
              </Link>
              <Link
                href="/register"
                className="inline-flex h-12 items-center rounded-xl border border-line bg-surface px-5 text-[14.5px] font-semibold text-ink transition-colors hover:border-accent/25 hover:bg-accent-soft/50"
              >
                Create a free account
              </Link>
            </div>

            <dl className="mt-9 grid max-w-lg grid-cols-3 gap-4 border-t border-line pt-5">
              {[
                ["Price records", quality ? String(quality.price_records) : "—"],
                ["Tests & procedures", quality ? String(quality.catalog_services) : "—"],
                ["From official sites", quality ? String(quality.official_records) : "—"],
              ].map(([label, value]) => (
                <div key={label}>
                  <dt className="text-[10px] font-bold uppercase tracking-[0.12em] text-muted">{label}</dt>
                  <dd className="tabular mt-1 font-display text-[26px] font-bold tracking-[-0.04em] text-ink">{value}</dd>
                </div>
              ))}
            </dl>
          </div>

          <div className="relative animate-fade-up">
            <div className="absolute -left-6 top-10 h-32 w-32 rounded-full bg-indigo-300/30 blur-3xl" />
            <div className="relative rounded-3xl border border-line bg-surface p-5 shadow-lift sm:p-6">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="inline-flex items-center gap-1.5 rounded-full bg-accent-soft px-2.5 py-1 text-[9.5px] font-bold uppercase tracking-[0.12em] text-accent-deep">
                    <span className="h-1.5 w-1.5 rounded-full bg-accent" />
                    Verified sample
                  </p>
                  <p className="mt-2 text-[13px] font-semibold text-ink">MRI Brain Plain · Bhopal</p>
                  <p className="mt-1 font-display text-[36px] font-bold leading-none tracking-[-0.04em] text-ink">
                    ₹4,098<span className="text-[18px] font-semibold text-muted"> – ₹6,000</span>
                  </p>
                </div>
                <span className="rounded-full border border-gold/25 bg-gold-soft px-2.5 py-1 text-[10px] font-bold text-[#8a4b05]">
                  Medium
                </span>
              </div>

              <div className="mt-5 space-y-2">
                {samples.map(([name, price, source]) => (
                  <div key={name} className="flex items-center justify-between gap-3 rounded-xl border border-line bg-canvas/60 px-3 py-2.5">
                    <div className="min-w-0">
                      <p className="truncate text-[12.5px] font-semibold text-ink">{name}</p>
                      <p className="truncate text-[10.5px] text-muted">{source}</p>
                    </div>
                    <p className="tabular shrink-0 text-[13px] font-bold text-ink">{price}</p>
                  </div>
                ))}
              </div>

              <div className="mt-4 flex items-center justify-between border-t border-line pt-3">
                <p className="text-[10.5px] text-muted">3 providers · 1 official · 2 directory</p>
                <span className="text-[10.5px] font-semibold text-accent">Source attached →</span>
              </div>
            </div>
            <p className="mt-3 text-center text-[10.5px] text-muted">
              Illustrative row from the PulseLine dataset · collected 20 Dec 2026
            </p>
          </div>
        </section>

        <section className="pb-12">
          <div className="mb-4 flex items-end justify-between gap-3">
            <div>
              <p className="text-[10.5px] font-bold uppercase tracking-[0.16em] text-accent">One workspace</p>
              <h2 className="mt-1 font-display text-[26px] font-bold tracking-[-0.035em] text-ink sm:text-[32px]">
                Four ways to take control
              </h2>
            </div>
            <p className="hidden max-w-xs text-right text-[11.5px] leading-relaxed text-muted sm:block">
              Same verified dataset behind every tool.
            </p>
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            {tools.map((tool) => (
              <Link
                key={tool.title}
                href={tool.href}
                className="group rounded-2xl border border-line bg-surface p-5 shadow-card transition-all hover:-translate-y-0.5 hover:border-accent/25 hover:shadow-lift"
              >
                <div className="flex items-start gap-3.5">
                  <span className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br ${tool.tone} text-white`}>
                    <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.7">
                      {tool.icon}
                    </svg>
                  </span>
                  <div>
                    <h3 className="font-display text-[18px] font-bold tracking-[-0.02em] text-ink">{tool.title}</h3>
                    <p className="mt-1.5 text-[12.5px] leading-relaxed text-muted">{tool.body}</p>
                    <span className="mt-3 inline-flex items-center gap-1.5 text-[12px] font-semibold text-accent">
                      {tool.cta}
                      <span aria-hidden className="transition-transform group-hover:translate-x-0.5">→</span>
                    </span>
                  </div>
                </div>
              </Link>
            ))}
          </div>
        </section>

        <section className="mb-12 overflow-hidden rounded-3xl bg-night text-white">
          <div className="relative grid gap-8 px-6 py-8 sm:px-8 md:grid-cols-[1fr_1fr] md:items-center">
            <div className="pointer-events-none absolute inset-0 aurora-mesh opacity-80" />
            <div className="relative">
              <p className="text-[10.5px] font-bold uppercase tracking-[0.16em] text-indigo-200">The rules we build by</p>
              <h2 className="mt-2 max-w-md font-display text-[28px] font-bold leading-tight tracking-[-0.035em]">
                A healthcare cost layer that shows its working.
              </h2>
              <p className="mt-3 max-w-md text-[13px] leading-relaxed text-slate-300">
                If the evidence is thin, PulseLine says so instead of filling the gap with a guess.
              </p>
            </div>
            <ul className="relative grid gap-2.5 text-[12.5px] leading-relaxed text-slate-300">
              {[
                "No diagnosis, prescription or invented rating.",
                "No price without a source URL and retrieval date.",
                "No city average built from one clinic’s rate.",
                "No claim of live bed availability.",
              ].map((item) => (
                <li key={item} className="flex gap-2.5 rounded-xl border border-white/10 bg-white/[0.05] px-3.5 py-2.5">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-300" />
                  {item}
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section className="mb-14 rounded-3xl border border-line bg-surface px-5 py-8 shadow-card sm:px-8">
          <div className="grid gap-7 md:grid-cols-[1fr_1fr] md:items-center">
            <div>
              <p className="text-[10.5px] font-bold uppercase tracking-[0.16em] text-muted">Where we are today</p>
              <h2 className="mt-1.5 font-display text-[24px] font-bold tracking-[-0.035em] text-ink">Built for Bhopal first</h2>
              <p className="mt-2 text-[13px] leading-relaxed text-muted">
                Add a city by adding attributable price records. The estimator, comparison and assistant all
                read from the same verified dataset.
              </p>
            </div>
            <div className="rounded-2xl border border-line bg-canvas/60 p-4">
              <p className="text-[10.5px] font-bold uppercase tracking-[0.12em] text-muted">Known gaps in this release</p>
              <ul className="mt-2.5 space-y-2 text-[11.5px] leading-relaxed text-muted">
                {(quality?.known_gaps || [
                  "Procedure package prices are not published by the providers researched.",
                  "Pathology coverage is one provider’s list, so city ranges are marked insufficient.",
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
      </main>

      <footer className="border-t border-line bg-surface/50 py-7">
        <div className="mx-auto flex w-full max-w-[1200px] flex-wrap items-center justify-between gap-3 px-5 text-[11.5px] text-muted">
          <span>© 2026 PulseLine · Bhopal, Madhya Pradesh</span>
          <span>Emergency: 108 · 112 · Tele-MANAS 14416</span>
        </div>
      </footer>
    </div>
  );
}
