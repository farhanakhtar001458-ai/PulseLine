"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Card, LinkButton, Notice, Provenance, Skeleton, money, dateShort } from "@/components/ui";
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

const TASKS = [
  {
    href: "/app/estimator",
    label: "Know the cost",
    body: "Pick a service, city and provider — see the range and exactly where it came from.",
    cta: "Open cost estimator",
    icon: "M5 3h14v18H5V3Zm3 5h8M8 12h3m3 0h2M8 16h3m3 0h2",
  },
  {
    href: "/app/finder",
    label: "Find care nearby",
    body: "Diagnostic centres and hospitals around a Bhopal locality, with directions.",
    cta: "Find a facility",
    icon: "M12 21s7-6.1 7-11a7 7 0 1 0-14 0c0 4.9 7 11 7 11Zm0-8.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z",
  },
  {
    href: "/app/assistant",
    label: "Ask in your language",
    body: "Hindi, English or Hinglish. Answers cite PulseLine records, or say they can't.",
    cta: "Ask the assistant",
    icon: "M4 5h16v11H9l-5 4V5Zm4 5h8m-8 3h5",
  },
] as const;

const PROMISES = [
  { label: "Prices carry a source", body: "Provider, protocol and date travel with every figure." },
  { label: "Gaps are shown as gaps", body: "If no published price exists we say so instead of guessing." },
  { label: "No ranking by cost", body: "A lower price never implies better or worse care." },
] as const;

export default function DashboardPage() {
  const { user } = useAuth();
  const { t } = useLang();
  const [plans, setPlans] = useState<Plan[]>([]);
  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const [planResult, appointmentResult] = await Promise.all([
          api<{ plans: Plan[] }>("/plans"),
          api<{ appointments: Appointment[] }>("/appointments"),
        ]);
        if (cancelled) return;
        setPlans(planResult.plans);
        setAppointments(appointmentResult.appointments);
      } catch {
        if (!cancelled) setFailed(true);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  const today = new Date();
  const activePlan = plans.find((plan) => plan.status === "active") ?? plans[0];
  const upcoming = appointments
    .filter((item) => item.status === "scheduled" && new Date(item.scheduled_for) >= today)
    .sort((a, b) => +new Date(a.scheduled_for) - +new Date(b.scheduled_for));
  const nextAppointment = upcoming[0];
  const firstName = user?.full_name?.trim().split(" ")[0];

  return (
    <div className="space-y-6">
      {/* ------------------------------------------------------------------ header */}
      <section aria-labelledby="home-title">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="accent" dot>Bhopal · launch city</Badge>
          <span className="text-[12px] text-muted">
            {today.toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })}
          </span>
        </div>
        <h1
          id="home-title"
          className="mt-3 font-display text-[26px] font-semibold leading-[1.15] tracking-[-0.025em] text-ink sm:text-[32px]"
        >
          {firstName ? `Namaste, ${firstName}.` : "Namaste."}{" "}
          <span className="text-accent">What are you planning today?</span>
        </h1>
        <p className="mt-2 max-w-2xl text-[14px] leading-relaxed text-muted">
          Start from the decision you are actually making — a scan, a hospital, a report or a budget.
          Every figure you see here is traceable, and empty means empty.
        </p>
        <div className="mt-4 flex flex-wrap gap-2.5">
          <LinkButton href="/app/estimator" size="md">Estimate a cost</LinkButton>
          <LinkButton href="/app/finder" variant="secondary" size="md">Find care nearby</LinkButton>
        </div>
      </section>

      {/* -------------------------------------------------------------- task cards */}
      <section aria-label="Start a task" className="grid gap-3 md:grid-cols-3">
        {TASKS.map((task) => (
          <Card key={task.href} className="group flex flex-col p-4 transition-colors hover:border-accent/35">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-mint-soft text-accent-deep">
              <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth={1.7}
                   strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                <path d={task.icon} />
              </svg>
            </span>
            <p className="mt-3 text-[14.5px] font-semibold text-ink">{task.label}</p>
            <p className="mt-1 flex-1 text-[12.5px] leading-relaxed text-muted">{task.body}</p>
            <Link
              href={task.href}
              className="mt-3 inline-flex items-center gap-1 text-[12.5px] font-semibold text-accent focus-ring hover:text-accent-deep"
            >
              {task.cta}
              <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth={1.8} aria-hidden>
                <path d="M3 8h10m-4-4 4 4-4 4" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </Link>
          </Card>
        ))}
      </section>

      {failed && (
        <Notice tone="warning" title="Some of your care data could not load">
          Your plans and appointments are unavailable right now. Cost estimates, the directory and the assistant
          still work — nothing you did was lost.
        </Notice>
      )}

      <div className="grid gap-4 lg:grid-cols-[1.55fr_1fr]">
        {/* ---------------------------------------------------------------- left */}
        <div className="space-y-4">
          <Card as="section" aria-labelledby="appointment-title" className="p-4 sm:p-5">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-accent">Care calendar</p>
                <h2 id="appointment-title" className="mt-1 font-display text-[17px] font-semibold text-ink">
                  Next appointment
                </h2>
              </div>
              <Link href="/app/planner?tab=appointments" className="text-[12.5px] font-semibold text-accent hover:text-accent-deep focus-ring">
                View all
              </Link>
            </div>

            {loading ? (
              <Skeleton className="mt-4 h-20 w-full" />
            ) : nextAppointment ? (
              <div className="mt-3 flex flex-wrap items-center gap-4 rounded-xl border border-line bg-canvas p-3.5">
                <div className="flex w-14 flex-col items-center rounded-lg border border-line bg-surface py-2">
                  <span className="text-[10px] font-semibold uppercase tracking-wide text-muted">
                    {new Date(nextAppointment.scheduled_for).toLocaleDateString("en-IN", { month: "short" })}
                  </span>
                  <span className="tabular text-[20px] font-semibold leading-tight text-ink">
                    {new Date(nextAppointment.scheduled_for).getDate()}
                  </span>
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[14px] font-semibold text-ink">{nextAppointment.title}</p>
                  <p className="mt-0.5 text-[12px] text-muted">
                    {dateShort(nextAppointment.scheduled_for)} ·{" "}
                    {new Date(nextAppointment.scheduled_for).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}
                  </p>
                </div>
                {nextAppointment.estimated_cost != null && (
                  <div className="text-right">
                    <p className="text-[10.5px] uppercase tracking-wide text-muted">Planned</p>
                    <p className="tabular text-[15px] font-semibold text-ink">{money(nextAppointment.estimated_cost)}</p>
                  </div>
                )}
              </div>
            ) : (
              <div className="mt-3 rounded-xl border border-dashed border-line bg-canvas px-4 py-5">
                <p className="text-[13px] font-medium text-ink">Nothing scheduled yet.</p>
                <p className="mt-1 text-[12px] leading-relaxed text-muted">
                  Reminders you add in the care planner are personal notes — PulseLine does not book appointments
                  with providers.
                </p>
                <Link href="/app/planner?tab=appointments" className="mt-2.5 inline-flex text-[12.5px] font-semibold text-accent hover:text-accent-deep focus-ring">
                  Add a reminder
                </Link>
              </div>
            )}
          </Card>

          <Card as="section" aria-labelledby="plan-title" className="p-4 sm:p-5">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-accent">Budget</p>
                <h2 id="plan-title" className="mt-1 font-display text-[17px] font-semibold text-ink">
                  {activePlan ? activePlan.title : "Care plan"}
                </h2>
              </div>
              <Link href="/app/planner" className="text-[12.5px] font-semibold text-accent hover:text-accent-deep focus-ring">
                Open planner
              </Link>
            </div>

            {loading ? (
              <Skeleton className="mt-4 h-16 w-full" />
            ) : activePlan ? (
              <div className="mt-3">
                <div className="grid grid-cols-3 gap-2">
                  <div className="rounded-lg border border-line bg-surface px-3 py-2">
                    <p className="text-[10.5px] uppercase tracking-wide text-muted">Estimated</p>
                    <p className="tabular text-[15px] font-semibold text-ink">{money(activePlan.totals.estimated)}</p>
                  </div>
                  <div className="rounded-lg border border-line bg-surface px-3 py-2">
                    <p className="text-[10.5px] uppercase tracking-wide text-muted">Spent</p>
                    <p className="tabular text-[15px] font-semibold text-ink">{money(activePlan.totals.actual)}</p>
                  </div>
                  <div className="rounded-lg border border-line bg-surface px-3 py-2">
                    <p className="text-[10.5px] uppercase tracking-wide text-muted">Budget</p>
                    <p className="tabular text-[15px] font-semibold text-ink">
                      {activePlan.totals.budget != null ? money(activePlan.totals.budget) : "Not set"}
                    </p>
                  </div>
                </div>
                {activePlan.totals.progress_percent != null && (
                  <div className="mt-3">
                    <div className="flex items-center justify-between text-[11.5px] text-muted">
                      <span>{activePlan.totals.items} item{activePlan.totals.items === 1 ? "" : "s"}</span>
                      <span className="tabular">{Math.round(activePlan.totals.progress_percent)}% of budget used</span>
                    </div>
                    <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-line" role="img"
                         aria-label={`${Math.round(activePlan.totals.progress_percent)} percent of budget used`}>
                      <div
                        className={activePlan.totals.progress_percent > 100 ? "h-full bg-alert" : "h-full bg-accent"}
                        style={{ width: `${Math.min(100, Math.max(2, activePlan.totals.progress_percent))}%` }}
                      />
                    </div>
                    {activePlan.totals.remaining != null && (
                      <p className="mt-1.5 text-[11.5px] text-muted">
                        {activePlan.totals.remaining >= 0
                          ? `${money(activePlan.totals.remaining)} left in this budget.`
                          : `${money(Math.abs(activePlan.totals.remaining))} over budget.`}
                      </p>
                    )}
                  </div>
                )}
              </div>
            ) : (
              <div className="mt-3 rounded-xl border border-dashed border-line bg-canvas px-4 py-5">
                <p className="text-[13px] font-medium text-ink">No care plan yet.</p>
                <p className="mt-1 text-[12px] leading-relaxed text-muted">
                  Build a plan with estimates, expenses and reminders, then export it as CSV or PDF.
                </p>
                <Link href="/app/planner" className="mt-2.5 inline-flex text-[12.5px] font-semibold text-accent hover:text-accent-deep focus-ring">
                  Create a plan
                </Link>
              </div>
            )}
          </Card>

          <section aria-label="How PulseLine works" className="grid gap-2.5 sm:grid-cols-3">
            {PROMISES.map((promise) => (
              <div key={promise.label} className="rounded-xl border border-line bg-surface px-3.5 py-3">
                <p className="flex items-center gap-1.5 text-[12px] font-semibold text-ink">
                  <svg viewBox="0 0 16 16" className="h-3.5 w-3.5 text-mint" fill="none" stroke="currentColor" strokeWidth={1.9} aria-hidden>
                    <path d="m3 8.5 3 3 7-7" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                  {promise.label}
                </p>
                <p className="mt-1 text-[11.5px] leading-relaxed text-muted">{promise.body}</p>
              </div>
            ))}
          </section>
        </div>

        {/* --------------------------------------------------------------- right */}
        <div className="space-y-4">
          <Card as="section" aria-labelledby="provenance-title" className="p-4 sm:p-5">
            <h2 id="provenance-title" className="font-display text-[15.5px] font-semibold text-ink">
              Where the numbers come from
            </h2>
            <p className="mt-1 text-[12px] leading-relaxed text-muted">
              Four kinds of evidence, never blended into one unlabelled figure.
            </p>
            <ul className="mt-3 space-y-2">
              {[
                { kind: "verified_price" as const, href: "/app/provider-prices", note: "A provider's own price list, with the protocol and date." },
                { kind: "government_rate" as const, href: "/app/rates", note: "CGHS-style reference rates — a benchmark, not a bill." },
                { kind: "modelled_estimate" as const, href: "/app/estimator?mode=modelled", note: "Computed from published records when no direct price exists." },
                { kind: "no_price_data" as const, href: "/app/estimator", note: "Shown plainly when there is nothing to price." },
              ].map((row) => (
                <li key={row.kind}>
                  <Link href={row.href} className="block rounded-lg border border-line px-3 py-2.5 transition-colors hover:border-accent/35 hover:bg-canvas focus-ring">
                    <Provenance kind={row.kind} />
                    <p className="mt-1.5 text-[11.5px] leading-relaxed text-muted">{row.note}</p>
                  </Link>
                </li>
              ))}
            </ul>
          </Card>

          <Card as="section" aria-labelledby="emergency-title" className="border-alert/25 p-4 sm:p-5">
            <h2 id="emergency-title" className="flex items-center gap-2 font-display text-[15.5px] font-semibold text-ink">
              <span className="h-2 w-2 rounded-full bg-alert" aria-hidden />
              Emergency
            </h2>
            <p className="mt-1 text-[12px] leading-relaxed text-muted">
              For chest pain, breathlessness, stroke signs, severe bleeding or accidents, call an ambulance
              first — do not wait for a cost estimate.
            </p>
            <div className="mt-3 flex gap-2">
              <a href="tel:108" className="flex-1 rounded-xl bg-alert px-3 py-2.5 text-center text-[13px] font-semibold text-white focus-ring">
                Call 108
              </a>
              <a href="tel:112" className="flex-1 rounded-xl border border-alert/30 bg-alert-soft px-3 py-2.5 text-center text-[13px] font-semibold text-alert focus-ring">
                Call 112
              </a>
            </div>
            <Link href="/app/emergency" className="mt-2 inline-flex text-[12px] font-semibold text-accent hover:text-accent-deep focus-ring">
              Nearby emergency facilities
            </Link>
          </Card>

          <Card as="section" className="p-4">
            <h2 className="font-display text-[13.5px] font-semibold text-ink">Need a human?</h2>
            <p className="mt-1 text-[11.5px] leading-relaxed text-muted">
              Ask the assistant, or check your account, consents and data controls.
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              <Link href="/app/assistant" className="rounded-lg border border-line px-2.5 py-1.5 text-[12px] font-medium text-ink hover:border-accent/35 focus-ring">
                Assistant
              </Link>
              <Link href="/app/profile" className="rounded-lg border border-line px-2.5 py-1.5 text-[12px] font-medium text-ink hover:border-accent/35 focus-ring">
                {t("account")}
              </Link>
            </div>
          </Card>
        </div>
      </div>

      <p className="rounded-xl border border-line bg-surface px-3.5 py-3 text-[11.5px] leading-relaxed text-muted">
        PulseLine is a cost and navigation tool, not a diagnostic service. It does not replace a clinician, does not
        recommend one hospital over another, and never presents a modelled figure as a provider quote.
      </p>
    </div>
  );
}
