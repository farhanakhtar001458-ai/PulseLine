"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Card, LinkButton, Skeleton, Stat, money } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useLang } from "@/lib/i18n";
import type { Plan } from "@/lib/types";

type Appointment = {
  id: string;
  title: string;
  scheduled_for: string;
  status: string;
  estimated_cost: number | null;
};

const ACTIONS = [
  {
    href: "/app/estimator",
    title: "Cost estimator",
    body: "MRI, CT, ultrasound, labs and procedures — with the source attached.",
    label: "Calculate a price",
    tone: "from-indigo-500 to-violet-500",
    icon: (
      <path d="M6 3h12v18H6zM9 7h6M9 11h6M9 15h3" strokeLinecap="round" />
    ),
  },
  {
    href: "/app/finder",
    title: "Find a centre",
    body: "Diagnostic centres and hospitals around a Bhopal locality.",
    label: "Open the map list",
    tone: "from-sky-500 to-cyan-500",
    icon: (
      <>
        <path d="M12 21s7-6.1 7-11a7 7 0 1 0-14 0c0 4.9 7 11 7 11Z" />
        <circle cx="12" cy="10" r="2.4" />
      </>
    ),
  },
  {
    href: "/app/assistant",
    title: "Ask the assistant",
    body: "Hindi, English or Hinglish. Answers grounded in PulseLine records.",
    label: "Start a conversation",
    tone: "from-fuchsia-500 to-pink-500",
    icon: (
      <>
        <path d="M4 5h16v11H9l-5 4V5Z" />
        <path d="M8 10h.01M12 10h.01M16 10h.01" strokeLinecap="round" strokeWidth="2.2" />
      </>
    ),
  },
  {
    href: "/app/reports",
    title: "Read a report",
    body: "Extract lab values beside their printed reference ranges.",
    label: "Upload a PDF",
    tone: "from-emerald-500 to-teal-500",
    icon: <path d="M6 3h8l4 4v14H6zM14 3v5h4M9 12h6M9 16h4" strokeLinecap="round" />,
  },
];

export default function DashboardPage() {
  const { user } = useAuth();
  const { t } = useLang();
  const [plans, setPlans] = useState<Plan[]>([]);
  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const [planResult, appointmentResult] = await Promise.all([
          api<{ plans: Plan[] }>("/plans").catch(() => ({ plans: [] })),
          api<{ appointments: Appointment[] }>("/appointments").catch(() => ({ appointments: [] })),
        ]);
        if (cancelled) return;
        setPlans(planResult.plans);
        setAppointments(appointmentResult.appointments);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  const activePlan = plans[0];
  const nextAppointment = appointments
    .filter((item) => item.status === "scheduled" && new Date(item.scheduled_for) >= new Date())
    .sort((a, b) => +new Date(a.scheduled_for) - +new Date(b.scheduled_for))[0];

  return (
    <div className="space-y-7">
      {/* ---------------------------------------------------------------- hero */}
      <section className="relative overflow-hidden rounded-3xl bg-night px-5 py-7 text-white shadow-lift sm:px-8 sm:py-9">
        <div className="pointer-events-none absolute inset-0 aurora-mesh opacity-90" />
        <div className="pointer-events-none absolute -right-16 -top-24 h-64 w-64 rounded-full bg-indigo-400/20 blur-3xl" />
        <div className="relative grid gap-8 lg:grid-cols-[1.35fr_0.65fr] lg:items-end">
          <div>
            <span className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/[0.08] px-3 py-1.5 text-[10.5px] font-bold uppercase tracking-[0.16em] text-indigo-100 backdrop-blur">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-300" />
              Bhopal · launch city
            </span>
            <h1 className="mt-4 max-w-2xl font-display text-[32px] font-bold leading-[1.06] tracking-[-0.04em] sm:text-[44px]">
              {user ? `Namaste, ${user.full_name.split(" ")[0]}.` : "Namaste."}
              <span className="block bg-gradient-to-r from-indigo-200 via-sky-200 to-fuchsia-200 bg-clip-text text-transparent">
                Know the cost before you book.
              </span>
            </h1>
            <p className="mt-3 max-w-xl text-[14px] leading-relaxed text-slate-300 sm:text-[15px]">
              {t("tagline")} Every figure comes from a published price list, with the provider,
              protocol, date and source attached.
            </p>
            <div className="mt-6 flex flex-wrap gap-2.5">
              <LinkButton href="/app/estimator" size="md" className="bg-white text-night hover:bg-indigo-50 shadow-none">
                Estimate a cost
              </LinkButton>
              <LinkButton
                href="/app/assistant"
                size="md"
                variant="secondary"
                className="border-white/20 bg-white/[0.08] text-white hover:border-white/35 hover:bg-white/[0.14]"
              >
                Ask the assistant
              </LinkButton>
            </div>
          </div>

          <div className="rounded-2xl border border-white/12 bg-white/[0.08] p-4 backdrop-blur">
            <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-indigo-200">How a range is built</p>
            <ul className="mt-3 space-y-2.5 text-[12px] leading-relaxed text-slate-300">
              {[
                ["01", "Match the exact protocol"],
                ["02", "Keep one current price per provider"],
                ["03", "Require three attributable records"],
              ].map(([number, text]) => (
                <li key={number} className="flex gap-2.5">
                  <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-md bg-white/10 text-[9px] font-bold text-indigo-100">
                    {number}
                  </span>
                  {text}
                </li>
              ))}
            </ul>
            <p className="mt-3 border-t border-white/10 pt-3 text-[10.5px] leading-relaxed text-slate-400">
              Thin evidence gets an honest “not enough data” — never an invented number.
            </p>
          </div>
        </div>
      </section>

      {/* ------------------------------------------------------------- actions */}
      <section>
        <div className="mb-3 flex items-end justify-between gap-3">
          <div>
            <p className="text-[10.5px] font-bold uppercase tracking-[0.15em] text-accent">Start here</p>
            <h2 className="mt-1 font-display text-[23px] font-bold tracking-[-0.03em] text-ink">What do you need today?</h2>
          </div>
          <span className="hidden text-[11.5px] text-muted sm:block">Tap a card to begin</span>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {ACTIONS.map((action) => (
            <Link
              key={action.href}
              href={action.href}
              className="group relative flex min-h-[172px] flex-col overflow-hidden rounded-2xl border border-line bg-surface p-4 shadow-card transition-all hover:-translate-y-0.5 hover:border-accent/25 hover:shadow-lift focus-ring"
            >
              <span
                className={`flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br ${action.tone} text-white shadow-[0_10px_22px_-14px_rgba(79,70,229,0.9)]`}
              >
                <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.7">
                  {action.icon}
                </svg>
              </span>
              <p className="mt-3.5 text-[14.5px] font-bold tracking-[-0.01em] text-ink">{action.title}</p>
              <p className="mt-1 text-[12px] leading-relaxed text-muted">{action.body}</p>
              <span className="mt-auto inline-flex items-center gap-1.5 pt-3 text-[12px] font-semibold text-accent">
                {action.label}
                <span aria-hidden className="transition-transform group-hover:translate-x-0.5">→</span>
              </span>
            </Link>
          ))}
        </div>
      </section>

      {/* --------------------------------------------------------------- care */}
      <section className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
        <Card className="p-5 sm:p-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p className="text-[10.5px] font-bold uppercase tracking-[0.14em] text-muted">Care plan budget</p>
              <h2 className="mt-1 font-display text-[19px] font-bold tracking-[-0.02em] text-ink">
                {activePlan ? activePlan.title : "Plan the whole episode, not one bill"}
              </h2>
            </div>
            <Link href="/app/planner" className="text-[12px] font-semibold text-accent hover:underline">
              Open planner
            </Link>
          </div>

          {loading ? (
            <div className="mt-5 space-y-3">
              <Skeleton className="h-16 w-full" />
              <Skeleton className="h-4 w-2/3" />
            </div>
          ) : activePlan ? (
            <>
              <div className="mt-4 grid gap-2.5 sm:grid-cols-3">
                <Stat label="Estimated" value={money(activePlan.totals.estimated)} />
                <Stat label="Spent" value={money(activePlan.totals.actual)} tone="accent" />
                <Stat label="Left" value={money(activePlan.totals.remaining)} />
              </div>
              {activePlan.budget ? (
                <div className="mt-4">
                  <div className="h-2 w-full overflow-hidden rounded-full bg-line">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-violet-500 transition-all"
                      style={{ width: `${Math.min(100, activePlan.totals.progress_percent || 0)}%` }}
                    />
                  </div>
                  <p className="mt-2 text-[11.5px] text-muted">
                    {activePlan.totals.progress_percent ?? 0}% of {money(activePlan.budget)} budget used
                  </p>
                </div>
              ) : null}
            </>
          ) : (
            <div className="mt-4 rounded-xl border border-dashed border-line bg-canvas/60 p-4">
              <p className="text-[13px] leading-relaxed text-muted">
                Create a care plan to compare estimated and actual spending across tests, visits and medicines.
              </p>
              <LinkButton href="/app/planner" size="sm" variant="secondary" className="mt-3">
                Create a plan
              </LinkButton>
            </div>
          )}
        </Card>

        <Card className="p-5 sm:p-6">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-[10.5px] font-bold uppercase tracking-[0.14em] text-muted">Next appointment</p>
              <h2 className="mt-1 font-display text-[19px] font-bold tracking-[-0.02em] text-ink">
                {nextAppointment ? "Coming up" : "Nothing scheduled"}
              </h2>
            </div>
            <Link href="/app/planner" className="text-[12px] font-semibold text-accent hover:underline">
              Calendar
            </Link>
          </div>

          {nextAppointment ? (
            <div className="mt-4 rounded-xl border border-line bg-canvas/50 p-3.5">
              <p className="text-[14px] font-semibold text-ink">{nextAppointment.title}</p>
              <p className="mt-1 text-[12px] text-muted">
                {new Date(nextAppointment.scheduled_for).toLocaleString("en-IN", {
                  day: "2-digit",
                  month: "short",
                  hour: "2-digit",
                  minute: "2-digit",
                })}
              </p>
              {nextAppointment.estimated_cost ? (
                <Badge tone="neutral">Est. {money(nextAppointment.estimated_cost)}</Badge>
              ) : null}
            </div>
          ) : (
            <p className="mt-4 text-[12.5px] leading-relaxed text-muted">
              Add an appointment with a reminder inside your care plan. PulseLine will keep the estimated cost beside it.
            </p>
          )}

          <div className="mt-4 rounded-xl bg-accent-soft/70 p-3.5">
            <p className="text-[11px] font-bold uppercase tracking-[0.12em] text-accent-deep">Good to know</p>
            <p className="mt-1 text-[12px] leading-relaxed text-accent-deep/80">
              A range needs at least three attributable provider prices. One clinic’s rate is never shown as the city average.
            </p>
          </div>
        </Card>
      </section>

      {/* ------------------------------------------------------------- trust */}
      <section className="grid gap-4 md:grid-cols-2">
        <Card className="p-5 sm:p-6">
          <h2 className="font-display text-[18px] font-bold tracking-[-0.02em] text-ink">What PulseLine will not do</h2>
          <ul className="mt-3 grid gap-2 text-[12.5px] leading-relaxed text-muted sm:grid-cols-2">
            {[
              "Diagnose you or name a disease as yours",
              "Recommend a medicine or dose",
              "Show a price without a source",
              "Invent doctors, ratings or availability",
            ].map((item) => (
              <li key={item} className="flex gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-accent" />
                {item}
              </li>
            ))}
          </ul>
        </Card>

        <Card className="border-alert/20 bg-alert-soft/50 p-5 sm:p-6">
          <h2 className="font-display text-[18px] font-bold tracking-[-0.02em] text-alert">Emergency? Do not wait for an app.</h2>
          <p className="mt-2 text-[12.5px] leading-relaxed text-[#7f1d3a]">
            Chest pain, breathlessness, unconsciousness, heavy bleeding or stroke signs need immediate help.
            Call 108 or 112 and go to the nearest emergency department.
          </p>
          <LinkButton href="/app/emergency" size="sm" variant="secondary" className="mt-3 border-alert/20 bg-white/70">
            Emergency facilities
          </LinkButton>
        </Card>
      </section>
    </div>
  );
}
