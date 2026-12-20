"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  Badge,
  Button,
  Card,
  ConfidenceMeter,
  EmptyState,
  LinkButton,
  SectionHeading,
  Skeleton,
  Stat,
  money,
} from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useLang } from "@/lib/i18n";
import type { Estimate, Plan } from "@/lib/types";

type Appointment = {
  id: string;
  title: string;
  scheduled_for: string;
  status: string;
  estimated_cost: number | null;
};

export default function DashboardPage() {
  const { user } = useAuth();
  const { t } = useLang();
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const [estimateResult, planResult, appointmentResult] = await Promise.all([
          api<Estimate>("/costs/estimate", {
            method: "POST",
            body: { service_key: "mri_brain_plain", city: "Bhopal" },
            auth: false,
          }),
          api<{ plans: Plan[] }>("/plans").catch(() => ({ plans: [] })),
          api<{ appointments: Appointment[] }>("/appointments").catch(() => ({ appointments: [] })),
        ]);
        if (cancelled) return;
        setEstimate(estimateResult);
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

  const quickActions = [
    { href: "/app/estimator", title: t("estimate"), body: "MRI, CT, USG, labs and procedures with source links.", icon: "₹" },
    { href: "/app/finder", title: t("find"), body: "Diagnostic centres and hospitals near a Bhopal locality.", icon: "◎" },
    { href: "/app/assistant", title: t("ask"), body: "Hindi, English or Hinglish. Grounded and guarded.", icon: "◍" },
    { href: "/app/reports", title: t("upload"), body: "Extract values and explain a lab report simply.", icon: "▤" },
  ];

  return (
    <div className="space-y-8">
      <section className="animate-fade-up">
        <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-accent">
          Bhopal · {new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })}
        </p>
        <div className="mt-1.5 flex flex-wrap items-end justify-between gap-3">
          <h1 className="font-display text-[30px] leading-tight tracking-[-0.015em] text-ink">
            {user ? `Namaste, ${user.full_name.split(" ")[0]}.` : "Namaste."}
          </h1>
          <p className="text-sm text-muted">{t("tagline")}</p>
        </div>
      </section>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {quickActions.map((action) => (
          <Link
            key={action.href}
            href={action.href}
            className="group rounded-xl border border-line bg-surface p-4 transition-all hover:border-accent/30 hover:shadow-card"
          >
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent-soft text-[14px] text-accent-deep">
              {action.icon}
            </span>
            <p className="mt-3 text-[13.5px] font-medium text-ink">{action.title}</p>
            <p className="mt-1 text-[12px] leading-relaxed text-muted">{action.body}</p>
            <span className="mt-2 inline-block text-[12px] text-accent opacity-0 transition-opacity group-hover:opacity-100">
              Open →
            </span>
          </Link>
        ))}
      </div>

      <div className="grid gap-5 lg:grid-cols-[1.35fr_1fr]">
        <Card className="p-5">
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">
                Live cost check
              </p>
              <h2 className="mt-1 font-display text-xl tracking-[-0.01em]">MRI Brain Plain, Bhopal</h2>
            </div>
            <LinkButton href="/app/estimator" variant="secondary" className="h-8 px-3 text-[12px]">
              Change test
            </LinkButton>
          </div>

          {loading ? (
            <div className="mt-6 space-y-3">
              <Skeleton className="h-12 w-56" />
              <Skeleton className="h-4 w-full" />
              <Skeleton className="h-24 w-full" />
            </div>
          ) : estimate?.status === "ok" && estimate.estimate ? (
            <>
              <div className="mt-5 flex flex-wrap items-end gap-x-6 gap-y-2">
                <p className="tabular font-display text-[40px] leading-none text-ink">
                  {money(estimate.estimate.expected)}
                </p>
                <p className="pb-1 text-sm text-muted">
                  range {money(estimate.estimate.minimum)} – {money(estimate.estimate.maximum)}
                </p>
              </div>
              <div className="mt-4 flex flex-wrap items-center gap-3">
                <ConfidenceMeter level={estimate.confidence_level} label={estimate.confidence || ""} />
                <Badge tone="neutral">{estimate.providers_compared} providers</Badge>
                <Badge tone={estimate.third_party_price_count ? "gold" : "accent"}>
                  {estimate.official_price_count} official · {estimate.third_party_price_count} directory
                </Badge>
              </div>

              <div className="mt-5 divide-y divide-line rounded-lg border border-line">
                {estimate.providers.slice(0, 4).map((provider) => (
                  <div key={provider.record_id} className="flex items-center justify-between gap-3 px-3 py-2.5">
                    <div className="min-w-0">
                      <p className="truncate text-[13px] font-medium text-ink">{provider.provider_name}</p>
                      <p className="truncate text-[11px] text-muted">
                        {provider.source_type === "official_website" ? "Own price list" : "Directory listing"} ·{" "}
                        verified {provider.last_verified_at}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="tabular text-[13px] font-medium">{money(provider.price)}</span>
                      <a href={provider.source_url} target="_blank" rel="noreferrer"
                         className="text-[11px] text-accent underline-offset-2 hover:underline">
                        source
                      </a>
                    </div>
                  </div>
                ))}
              </div>
              <p className="mt-3 text-[11.5px] leading-relaxed text-muted">{estimate.disclaimer}</p>
            </>
          ) : (
            <div className="mt-5">
              <EmptyState
                title="No range available right now"
                body={estimate?.insufficient_data_reason || estimate?.message || "The dataset is still loading."}
              />
            </div>
          )}
        </Card>

        <div className="space-y-5">
          <Card className="p-5">
            <div className="flex items-center justify-between">
              <h2 className="text-[13px] font-medium text-ink">Care plan budget</h2>
              <Link href="/app/planner" className="text-[12px] text-accent hover:underline">
                Open
              </Link>
            </div>
            {activePlan ? (
              <>
                <p className="mt-1 text-[12px] text-muted">{activePlan.title}</p>
                <div className="mt-4 grid grid-cols-3 gap-3">
                  <Stat label="Estimated" value={money(activePlan.totals.estimated)} />
                  <Stat label="Spent" value={money(activePlan.totals.actual)} tone="accent" />
                  <Stat label="Left" value={money(activePlan.totals.remaining)} />
                </div>
                {activePlan.budget ? (
                  <div className="mt-4">
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-line">
                      <div
                        className="h-full rounded-full bg-accent transition-all"
                        style={{ width: `${Math.min(100, activePlan.totals.progress_percent || 0)}%` }}
                      />
                    </div>
                    <p className="mt-1.5 text-[11px] text-muted">
                      {activePlan.totals.progress_percent ?? 0}% of {money(activePlan.budget)} budget used
                    </p>
                  </div>
                ) : null}
              </>
            ) : (
              <div className="mt-3">
                <p className="text-[12.5px] leading-relaxed text-muted">
                  No care plan yet. Create one to track estimated versus actual spending.
                </p>
                <LinkButton href="/app/planner" className="mt-3 h-8 px-3 text-[12px]" variant="secondary">
                  Create a plan
                </LinkButton>
              </div>
            )}
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between">
              <h2 className="text-[13px] font-medium text-ink">Next appointment</h2>
              <Link href="/app/planner" className="text-[12px] text-accent hover:underline">
                Calendar
              </Link>
            </div>
            {nextAppointment ? (
              <div className="mt-3">
                <p className="text-[13px] font-medium text-ink">{nextAppointment.title}</p>
                <p className="mt-1 text-[12px] text-muted">
                  {new Date(nextAppointment.scheduled_for).toLocaleString("en-IN", {
                    day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit",
                  })}
                </p>
                {nextAppointment.estimated_cost ? (
                  <Badge tone="neutral" >Est. {money(nextAppointment.estimated_cost)}</Badge>
                ) : null}
              </div>
            ) : (
              <p className="mt-3 text-[12.5px] leading-relaxed text-muted">
                Nothing scheduled. Add an appointment with a reminder in the care plan.
              </p>
            )}
          </Card>
        </div>
      </div>

      <section className="grid gap-5 md:grid-cols-[1fr_1fr]">
        <Card className="p-5">
          <h2 className="text-[13px] font-medium text-ink">How PulseLine computes this</h2>
          <ol className="mt-3 space-y-2 text-[12.5px] leading-relaxed text-muted">
            <li><span className="font-medium text-ink">1.</span> Match the exact protocol (plain, contrast, screening are separate).</li>
            <li><span className="font-medium text-ink">2.</span> Drop expired records and keep one current price per provider.</li>
            <li><span className="font-medium text-ink">3.</span> Require at least three attributable prices before showing a range.</li>
            <li><span className="font-medium text-ink">4.</span> Weight the provider&apos;s own website above directory listings.</li>
          </ol>
          <Link href="/app/estimator" className="mt-4 inline-block text-[12px] font-medium text-accent">
            See the full breakdown →
          </Link>
        </Card>
        <Card className="border-alert/20 bg-alert-soft/40 p-5">
          <h2 className="text-[13px] font-medium text-alert">Emergency</h2>
          <p className="mt-2 text-[12.5px] leading-relaxed text-[#5c2a1c]">
            Chest pain, breathlessness, unconsciousness, heavy bleeding or stroke signs are emergencies.
            Call 108 or 112 and go to the nearest emergency department — do not wait for an app.
          </p>
          <LinkButton href="/app/emergency" variant="secondary" className="mt-3 h-8 px-3 text-[12px]">
            Emergency facilities
          </LinkButton>
        </Card>
      </section>
    </div>
  );
}
