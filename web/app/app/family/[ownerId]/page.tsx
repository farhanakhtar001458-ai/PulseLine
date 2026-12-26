"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Badge,
  Button,
  DataNote,
  EmptyState,
  ErrorNote,
  PageHeader,
  Skeleton,
  Tabs,
  cx,
  dateShort,
  money,
} from "@/components/ui";
import { ApiError } from "@/lib/api";
import {
  FamilyOverview,
  SharedAppointment,
  SharedPlan,
  SharedReport,
  getFamily,
  getSharedAppointments,
  getSharedPlans,
  getSharedReports,
} from "@/lib/family";

type TabId = "reports" | "plans" | "appointments";

type TabState<T> =
  | { kind: "loading" }
  | { kind: "ready"; items: T[] }
  | { kind: "denied"; message: string }
  | { kind: "error"; message: string };

const TAB_LABELS: Record<TabId, string> = {
  reports: "Reports",
  plans: "Plans",
  appointments: "Appointments",
};

const card =
  "rounded-[20px] border border-line bg-surface p-4 shadow-[inset_0_1px_0_rgba(255,255,255,0.9),0_1px_2px_rgba(23,43,50,0.05)] sm:p-5";

function IconLock({ className = "h-4 w-4" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.9} strokeLinecap="round"
         strokeLinejoin="round" className={className} aria-hidden>
      <rect x="4" y="10" width="16" height="10" rx="2" />
      <path d="M8 10V7a4 4 0 0 1 8 0v3" />
    </svg>
  );
}

function IconEye({ className = "h-5 w-5" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round"
         strokeLinejoin="round" className={className} aria-hidden>
      <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z" />
      <circle cx="12" cy="12" r="3" />
    </svg>
  );
}

function IconRefresh({ className = "h-4 w-4" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.9} strokeLinecap="round"
         strokeLinejoin="round" className={className} aria-hidden>
      <path d="M21 12a9 9 0 1 1-3-6.7L21 8" />
      <path d="M21 3v5h-5" />
    </svg>
  );
}

function errorMessage(error: unknown, fallback: string) {
  return error instanceof ApiError ? error.message : fallback;
}

function stateFrom<T, Envelope>(
  result: PromiseSettledResult<Envelope>,
  pick: (value: Envelope) => T[],
  label: string,
  kind: "reports" | "plans" | "appointments"
): TabState<T> {
  if (result.status === "fulfilled") return { kind: "ready", items: pick(result.value) };
  const error = result.reason;
  if (error instanceof ApiError && error.status === 403) {
    return {
      kind: "denied",
      message:
        error.message ||
        `The account owner has not granted access to ${TAB_LABELS[kind].toLowerCase()}.`,
    };
  }
  return { kind: "error", message: errorMessage(error, `Could not load ${label}.`) };
}

function LoadingBlock() {
  return (
    <div className="space-y-2">
      {[0, 1, 2].map((key) => (
        <Skeleton key={key} className="h-16 w-full" />
      ))}
    </div>
  );
}

export default function SharedFamilyPage() {
  const params = useParams<{ ownerId: string }>();
  const ownerId = typeof params?.ownerId === "string" ? params.ownerId : "";

  const [tab, setTab] = useState<TabId>("reports");
  const [overview, setOverview] = useState<FamilyOverview | null>(null);
  const [reports, setReports] = useState<TabState<SharedReport>>({ kind: "loading" });
  const [plans, setPlans] = useState<TabState<SharedPlan>>({ kind: "loading" });
  const [appointments, setAppointments] = useState<TabState<SharedAppointment>>({ kind: "loading" });
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const load = useCallback(async () => {
    if (!ownerId) return;
    setLoading(true);
    setPageError(null);
    setReports({ kind: "loading" });
    setPlans({ kind: "loading" });
    setAppointments({ kind: "loading" });

    const [family, reportResult, planResult, appointmentResult] = await Promise.allSettled([
      getFamily(),
      getSharedReports(ownerId),
      getSharedPlans(ownerId),
      getSharedAppointments(ownerId),
    ]);

    if (family.status === "fulfilled") setOverview(family.value);

    setReports(stateFrom(reportResult, (value) => value.reports, "the shared reports", "reports"));
    setPlans(stateFrom(planResult, (value) => value.plans, "the shared care plans", "plans"));
    setAppointments(
      stateFrom(appointmentResult, (value) => value.appointments, "the shared appointments", "appointments")
    );

    if (
      reportResult.status === "rejected" &&
      planResult.status === "rejected" &&
      appointmentResult.status === "rejected"
    ) {
      const first = reportResult.reason;
      if (!(first instanceof ApiError) || first.status !== 403) {
        setPageError(errorMessage(first, "Could not load anything shared with you."));
      }
    }
    setLoading(false);
  }, [ownerId]);

  useEffect(() => {
    void load();
  }, [load, reloadKey]);

  const sharedOwner = useMemo(
    () => overview?.shared_with_me.find((owner) => owner.user_id === ownerId) ?? null,
    [overview, ownerId]
  );

  const grantedCount = useMemo(() => {
    const states = [reports, plans, appointments];
    return states.filter((state) => state.kind === "ready").length;
  }, [reports, plans, appointments]);

  const counts = {
    reports: reports.kind === "ready" ? reports.items.length : null,
    plans: plans.kind === "ready" ? plans.items.length : null,
    appointments: appointments.kind === "ready" ? appointments.items.length : null,
  };

  function renderDenied(message: string, label: string) {
    return (
      <div className="rounded-2xl border border-gold/30 bg-gold-soft px-4 py-4">
        <p className="flex items-center gap-2 text-[13px] font-semibold text-[#7c4c07]">
          <IconLock className="h-4 w-4" />
          No access to {label}
        </p>
        <p className="mt-1 text-[12.5px] leading-relaxed text-[#7c4c07]">{message}</p>
        <p className="mt-2 text-[12px] leading-relaxed text-[#7c4c07]">
          Only the account owner can switch this on, and the change applies immediately — ask them to
          enable it from their profile.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <PageHeader
        breadcrumbs={[
          { label: "PulseLine", href: "/app" },
          { label: "Family sharing", href: "/app/family" },
          { label: "Shared with me" },
        ]}
        eyebrow="Family sharing"
        title={sharedOwner ? `${sharedOwner.full_name}'s health overview` : "Shared with you"}
        description="Everything on this page belongs to your relative. It is a read-only view — nothing here can be edited, deleted or downloaded from your account."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="accent" dot>
              Shared with you — view only
            </Badge>
            <Link
              href="/app/family"
              className="inline-flex h-11 items-center rounded-xl border border-line bg-surface px-4 text-[13.5px] font-semibold text-ink transition-colors hover:border-accent/40 focus-ring"
            >
              Manage family access
            </Link>
          </div>
        }
      />

      <ErrorNote message={pageError} />

      {!loading && !sharedOwner && (
        <div className={card}>
          <p className="text-[13px] font-semibold text-ink">This account has not shared anything with you</p>
          <p className="mt-1 text-[12.5px] leading-relaxed text-muted">
            Access can be granted, narrowed or removed at any time by the account owner. If you think
            you should have access, ask them to check their family settings.
          </p>
          <div className="mt-3">
            <Button variant="secondary" size="sm" onClick={() => setReloadKey((value) => value + 1)}>
              <IconRefresh /> Check again
            </Button>
          </div>
        </div>
      )}

      {sharedOwner && (
        <div className={card}>
          <div className="flex flex-wrap items-center gap-2">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-accent-soft text-accent-deep">
              <IconEye />
            </span>
            <div className="min-w-0">
              <p className="text-[13px] font-semibold text-ink">{sharedOwner.full_name}</p>
              <p className="text-[11.5px] text-muted">
                {grantedCount} of 3 data types shared ·{" "}
                {sharedOwner.can_view_reports ? "reports" : "reports off"} ·{" "}
                {sharedOwner.can_view_plans ? "plans" : "plans off"} ·{" "}
                {sharedOwner.can_view_appointments ? "appointments" : "appointments off"}
              </p>
            </div>
          </div>
        </div>
      )}

      <Tabs<TabId>
        label="Shared data"
        value={tab}
        onChange={setTab}
        tabs={[
          { id: "reports", label: "Reports", hint: counts.reports !== null ? String(counts.reports) : undefined },
          { id: "plans", label: "Plans", hint: counts.plans !== null ? String(counts.plans) : undefined },
          {
            id: "appointments",
            label: "Appointments",
            hint: counts.appointments !== null ? String(counts.appointments) : undefined,
          },
        ]}
      />

      <div className={cx(card, "min-h-[220px]")}>
        {tab === "reports" && (
          <section aria-label="Shared reports" className="space-y-3">
            {loading || reports.kind === "loading" ? (
              <LoadingBlock />
            ) : reports.kind === "denied" ? (
              renderDenied(reports.message, "reports")
            ) : reports.kind === "error" ? (
              <div className="space-y-2">
                <ErrorNote message={reports.message} />
                <Button variant="secondary" size="sm" onClick={() => setReloadKey((value) => value + 1)}>
                  <IconRefresh /> Retry
                </Button>
              </div>
            ) : !reports.items.length ? (
              <EmptyState
                title="No reports shared yet"
                body="When your relative uploads a report, it appears here as soon as it is processed. Report files are never downloadable from your account."
              />
            ) : (
              <ul className="divide-y divide-line">
                {reports.items.map((report) => (
                  <li key={report.id} className="flex flex-wrap items-center justify-between gap-2 py-3 first:pt-0">
                    <div className="min-w-0">
                      <p className="truncate text-[13px] font-medium text-ink">{report.filename}</p>
                      <p className="text-[11.5px] text-muted">
                        Uploaded {dateShort(report.created_at)}
                        {report.ocr_engine ? ` · read by ${report.ocr_engine}` : ""}
                      </p>
                    </div>
                    <Badge tone={report.status === "processed" ? "success" : "neutral"}>{report.status}</Badge>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}

        {tab === "plans" && (
          <section aria-label="Shared care plans" className="space-y-3">
            {loading || plans.kind === "loading" ? (
              <LoadingBlock />
            ) : plans.kind === "denied" ? (
              renderDenied(plans.message, "care plans")
            ) : plans.kind === "error" ? (
              <div className="space-y-2">
                <ErrorNote message={plans.message} />
                <Button variant="secondary" size="sm" onClick={() => setReloadKey((value) => value + 1)}>
                  <IconRefresh /> Retry
                </Button>
              </div>
            ) : !plans.items.length ? (
              <EmptyState
                title="No care plans shared yet"
                body="A care plan appears here once your relative builds one. Budgets and costs are theirs, shown for context only."
              />
            ) : (
              <ul className="space-y-3">
                {plans.items.map((plan) => (
                  <li key={plan.id} className="rounded-2xl border border-line bg-canvas p-3.5">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="text-[13px] font-semibold text-ink">{plan.title}</p>
                        {plan.description && (
                          <p className="mt-0.5 text-[12px] leading-relaxed text-muted">{plan.description}</p>
                        )}
                      </div>
                      <Badge tone={plan.status === "active" ? "accent" : "neutral"}>{plan.status}</Badge>
                    </div>
                    <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-[12px] sm:grid-cols-4">
                      <div>
                        <dt className="text-[10.5px] uppercase tracking-[0.06em] text-muted">Items</dt>
                        <dd className="font-medium text-ink">{plan.totals?.items ?? plan.items.length}</dd>
                      </div>
                      <div>
                        <dt className="text-[10.5px] uppercase tracking-[0.06em] text-muted">Estimated</dt>
                        <dd className="tabular font-medium text-ink">{money(plan.totals?.estimated)}</dd>
                      </div>
                      <div>
                        <dt className="text-[10.5px] uppercase tracking-[0.06em] text-muted">Spent</dt>
                        <dd className="tabular font-medium text-ink">{money(plan.totals?.actual)}</dd>
                      </div>
                      <div>
                        <dt className="text-[10.5px] uppercase tracking-[0.06em] text-muted">Budget</dt>
                        <dd className="tabular font-medium text-ink">{money(plan.budget)}</dd>
                      </div>
                    </dl>
                    {(plan.start_date || plan.end_date) && (
                      <p className="mt-2 text-[11.5px] text-muted">
                        {plan.start_date ? dateShort(plan.start_date) : "—"} to{" "}
                        {plan.end_date ? dateShort(plan.end_date) : "ongoing"}
                      </p>
                    )}
                    {plan.items.length > 0 && (
                      <ul className="mt-3 space-y-1.5 border-t border-line pt-2.5">
                        {plan.items.slice(0, 6).map((item) => (
                          <li key={item.id} className="flex items-baseline justify-between gap-3 text-[12px]">
                            <span className="min-w-0 truncate text-ink">{item.title}</span>
                            <span className="shrink-0 text-muted">
                              {item.due_date ? dateShort(item.due_date) : item.status}
                            </span>
                          </li>
                        ))}
                        {plan.items.length > 6 && (
                          <li className="text-[11.5px] text-muted">
                            +{plan.items.length - 6} more item{plan.items.length - 6 === 1 ? "" : "s"}
                          </li>
                        )}
                      </ul>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}

        {tab === "appointments" && (
          <section aria-label="Shared appointments" className="space-y-3">
            {loading || appointments.kind === "loading" ? (
              <LoadingBlock />
            ) : appointments.kind === "denied" ? (
              renderDenied(appointments.message, "appointments")
            ) : appointments.kind === "error" ? (
              <div className="space-y-2">
                <ErrorNote message={appointments.message} />
                <Button variant="secondary" size="sm" onClick={() => setReloadKey((value) => value + 1)}>
                  <IconRefresh /> Retry
                </Button>
              </div>
            ) : !appointments.items.length ? (
              <EmptyState
                title="No appointments shared yet"
                body="Upcoming and past reminders appear here when your relative adds one. PulseLine does not book appointments, and you cannot change or delete them."
              />
            ) : (
              <ul className="divide-y divide-line">
                {appointments.items.map((appointment) => (
                  <li key={appointment.id} className="flex flex-wrap items-center justify-between gap-2 py-3 first:pt-0">
                    <div className="min-w-0">
                      <p className="truncate text-[13px] font-medium text-ink">{appointment.title}</p>
                      <p className="text-[11.5px] text-muted">
                        {new Date(appointment.scheduled_for).toLocaleString("en-IN", {
                          day: "2-digit",
                          month: "short",
                          year: "numeric",
                          hour: "2-digit",
                          minute: "2-digit",
                        })}
                        {appointment.estimated_cost ? ` · est. ${money(appointment.estimated_cost)}` : ""}
                      </p>
                      {appointment.notes && (
                        <p className="mt-0.5 line-clamp-2 text-[11.5px] leading-relaxed text-muted">
                          {appointment.notes}
                        </p>
                      )}
                    </div>
                    <Badge tone={appointment.status === "cancelled" ? "neutral" : "accent"}>
                      {appointment.status}
                    </Badge>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}
      </div>

      <DataNote>
        <strong className="font-semibold text-ink">Why this is read-only.</strong> PulseLine family
        sharing is view-only in both directions: you cannot edit, delete, download or book anything on
        your relative&apos;s account, and they cannot do so on yours. Access can be withdrawn at any
        moment, and it stops on their next request.
      </DataNote>
    </div>
  );
}
