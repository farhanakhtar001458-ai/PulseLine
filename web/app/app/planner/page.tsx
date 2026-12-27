"use client";

import { useEffect, useState } from "react";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorNote,
  Field,
  Input,
  PageHeader,
  Select,
  Skeleton,
  cx,
  dateShort,
  money,
} from "@/components/ui";
import { api, ApiError, downloadFile } from "@/lib/api";
import type { Plan } from "@/lib/types";

type Appointment = {
  id: string;
  title: string;
  scheduled_for: string;
  status: string;
  estimated_cost: number | null;
  actual_cost: number | null;
};

type Expense = {
  id: string;
  label: string;
  amount: number;
  category: string;
  kind: string;
  incurred_on: string | null;
};

export default function PlannerPage() {
  const [plans, setPlans] = useState<Plan[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [expenses, setExpenses] = useState<Expense[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [newPlan, setNewPlan] = useState({ title: "", budget: "" });
  const [item, setItem] = useState({ title: "", kind: "test", estimated_cost: "", due_date: "" });
  const [expense, setExpense] = useState({ label: "", amount: "", category: "diagnostics" });
  const [appointment, setAppointment] = useState({ title: "", when: "", cost: "" });

  useEffect(() => {
    const tab = new URLSearchParams(window.location.search).get("tab");
    if (tab !== "appointments") return;
    const timer = window.setTimeout(() => {
      document.getElementById("appointments")?.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 400);
    return () => window.clearTimeout(timer);
  }, [loading]);

  async function load() {
    try {
      const [planData, appointmentData, expenseData] = await Promise.all([
        api<{ plans: Plan[] }>("/plans"),
        api<{ appointments: Appointment[] }>("/appointments"),
        api<{ expenses: Expense[] }>("/expenses"),
      ]);
      setPlans(planData.plans);
      setAppointments(appointmentData.appointments);
      setExpenses(expenseData.expenses);
      setActiveId((current) => current ?? planData.plans[0]?.id ?? null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load your plan");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  const active = plans.find((plan) => plan.id === activeId) || null;

  async function createPlan() {
    setError(null);
    try {
      const created = await api<Plan>("/plans", {
        method: "POST",
        body: {
          title: newPlan.title.trim(),
          budget: newPlan.budget ? Number(newPlan.budget) : null,
        },
      });
      setNewPlan({ title: "", budget: "" });
      await load();
      setActiveId(created.id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create the plan");
    }
  }

  async function addItem() {
    if (!active) return;
    setError(null);
    try {
      await api(`/plans/${active.id}/items`, {
        method: "POST",
        body: {
          title: item.title.trim(),
          kind: item.kind,
          estimated_cost: item.estimated_cost ? Number(item.estimated_cost) : null,
          due_date: item.due_date || null,
        },
      });
      setItem({ title: "", kind: "test", estimated_cost: "", due_date: "" });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add the item");
    }
  }

  async function markDone(itemId: string, cost: number | null) {
    if (!active) return;
    const target = active.items.find((entry) => entry.id === itemId);
    if (!target) return;
    try {
      await api(`/plans/${active.id}/items/${itemId}`, {
        method: "PUT",
        body: {
          ...target,
          status: "completed",
          actual_cost: cost ?? target.actual_cost ?? target.estimated_cost ?? 0,
        },
      });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update the item");
    }
  }

  async function addExpense() {
    setError(null);
    try {
      await api("/expenses", {
        method: "POST",
        body: {
          label: expense.label.trim(),
          amount: Number(expense.amount),
          category: expense.category,
          kind: "actual",
          incurred_on: new Date().toISOString().slice(0, 10),
        },
      });
      setExpense({ label: "", amount: "", category: "diagnostics" });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not record the expense");
    }
  }

  async function addAppointment() {
    setError(null);
    try {
      await api("/appointments", {
        method: "POST",
        body: {
          title: appointment.title.trim(),
          scheduled_for: new Date(appointment.when).toISOString(),
          estimated_cost: appointment.cost ? Number(appointment.cost) : null,
          reminder_at: new Date(new Date(appointment.when).getTime() - 24 * 3600 * 1000).toISOString(),
        },
      });
      setAppointment({ title: "", when: "", cost: "" });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add the appointment");
    }
  }

  async function deletePlan(planId: string) {
    setError(null);
    try {
      await api(`/plans/${planId}`, { method: "DELETE" });
      if (activeId === planId) setActiveId(null);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the plan");
    }
  }

  async function deleteItem(itemId: string) {
    if (!active) return;
    setError(null);
    try {
      await api(`/plans/${active.id}/items/${itemId}`, { method: "DELETE" });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the item");
    }
  }

  async function deleteExpense(expenseId: string) {
    setError(null);
    try {
      await api(`/expenses/${expenseId}`, { method: "DELETE" });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the expense");
    }
  }

  async function updateAppointmentStatus(appointmentId: string, status: string) {
    setError(null);
    try {
      await api(`/appointments/${appointmentId}`, {
        method: "PUT",
        body: { status },
      });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update the reminder");
    }
  }

  async function deleteAppointment(appointmentId: string) {
    setError(null);
    try {
      await api(`/appointments/${appointmentId}`, { method: "DELETE" });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the reminder");
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: "PulseLine", href: "/app" }, { label: "My health" }, { label: "Care planner" }]}
        eyebrow="Care planner"
        title="Plan the spend, track what actually happened"
        description="Estimated amounts are indicative; actual amounts are what you paid. Appointments you add here are personal reminders — PulseLine does not book with any provider."
        actions={
          <div className="flex gap-2">
            <Button type="button" size="sm" variant="secondary" disabled={!active}
                    onClick={() => active && downloadFile(`/plans/${active.id}/export.csv`, "pulseline-plan.csv").catch((err) => setError(err instanceof ApiError ? err.message : "CSV export failed"))}>
              CSV
            </Button>
            <Button type="button" size="sm" variant="secondary" disabled={!active}
                    onClick={() => active && downloadFile(`/plans/${active.id}/export.pdf`, "pulseline-plan.pdf").catch((err) => setError(err instanceof ApiError ? err.message : "PDF export failed"))}>
              PDF summary
            </Button>
          </div>
        }
      />

      <ErrorNote message={error} />

      <div className="grid gap-5 lg:grid-cols-[1.5fr_1fr]">
        <div className="space-y-4">
          <Card className="p-4 sm:p-5">
            <div className="flex flex-wrap items-end gap-2">
              <div className="min-w-[180px] flex-1">
                <Field label="Plan" htmlFor="plan">
                  <Select id="plan" value={activeId || ""} onChange={(event) => setActiveId(event.target.value)}>
                    {plans.map((plan) => (
                      <option key={plan.id} value={plan.id}>{plan.title}</option>
                    ))}
                    {plans.length === 0 && <option value="">No plans yet</option>}
                  </Select>
                </Field>
              </div>
              {active && (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  className="text-alert hover:bg-alert-soft hover:text-alert"
                  onClick={() => void deletePlan(active.id)}
                >
                  Delete plan
                </Button>
              )}
              <div className="w-[150px]">
                <Field label="New plan" htmlFor="new-plan">
                  <Input id="new-plan" value={newPlan.title} placeholder="e.g. Knee care"
                         onChange={(event) => setNewPlan((prev) => ({ ...prev, title: event.target.value }))} />
                </Field>
              </div>
              <div className="w-[120px]">
                <Field label="Budget" htmlFor="budget">
                  <Input id="budget" value={newPlan.budget} inputMode="numeric" placeholder="₹"
                         onChange={(event) => setNewPlan((prev) => ({ ...prev, budget: event.target.value }))} />
                </Field>
              </div>
              <Button type="button" onClick={createPlan} disabled={newPlan.title.trim().length < 2}>Create</Button>
            </div>
          </Card>

          {active ? (
            <>
              <div className="grid grid-cols-3 gap-3">
                <Card className="p-4">
                  <p className="text-[10.5px] uppercase tracking-[0.08em] text-muted">Estimated</p>
                  <p className="tabular mt-1 text-[19px] font-semibold text-ink">{money(active.totals.estimated)}</p>
                </Card>
                <Card className="p-4">
                  <p className="text-[10.5px] uppercase tracking-[0.08em] text-muted">Actual spend</p>
                  <p className="tabular mt-1 text-xl font-semibold text-accent">{money(active.totals.actual)}</p>
                </Card>
                <Card className="p-4">
                  <p className="text-[10.5px] uppercase tracking-[0.08em] text-muted">Remaining</p>
                  <p className="tabular mt-1 text-[19px] font-semibold text-ink">{money(active.totals.remaining)}</p>
                </Card>
              </div>

              <Card className="overflow-hidden">
                <div className="flex items-center justify-between border-b border-line px-5 py-3">
                  <h3 className="text-[13.5px] font-semibold text-ink">Plan items</h3>
                  <Badge tone="neutral">{active.items.length}</Badge>
                </div>
                {active.items.length === 0 ? (
                  <div className="p-5">
                    <EmptyState title="No items yet" body="Add a diagnostic test, appointment or follow-up with an estimated cost." />
                  </div>
                ) : (
                  <ul className="divide-y divide-line">
                    {active.items.map((entry) => (
                      <li key={entry.id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3">
                        <div className="min-w-0">
                          <p className={cx("text-[13px] font-medium", entry.status === "completed" && "line-through text-muted")}>
                            {entry.title}
                          </p>
                          <p className="text-[11px] text-muted">
                            {entry.kind.replaceAll("_", " ")} · due {dateShort(entry.due_date)} ·{" "}
                            {entry.status}
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="tabular text-[12.5px]">
                            {entry.actual_cost !== null ? money(entry.actual_cost) : money(entry.estimated_cost)}
                          </span>
                          {entry.status !== "completed" && (
                            <Button type="button" size="sm" variant="ghost" onClick={() => markDone(entry.id, entry.estimated_cost)}>
                              Mark done
                            </Button>
                          )}
                          <Button
                            type="button"
                            size="sm"
                            variant="ghost"
                            className="text-alert hover:bg-alert-soft hover:text-alert"
                            aria-label={`Delete plan item ${entry.title}`}
                            onClick={() => void deleteItem(entry.id)}
                          >
                            Delete
                          </Button>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
                <div className="border-t border-line p-4">
                  <div className="grid gap-2 md:grid-cols-[1.4fr_0.8fr_0.8fr_0.8fr_auto] md:items-end">
                    <Field label="Item" htmlFor="item-title">
                      <Input id="item-title" value={item.title} placeholder="MRI knee"
                             onChange={(event) => setItem((prev) => ({ ...prev, title: event.target.value }))} />
                    </Field>
                    <Field label="Type" htmlFor="item-kind">
                      <Select id="item-kind" value={item.kind}
                              onChange={(event) => setItem((prev) => ({ ...prev, kind: event.target.value }))}>
                        <option value="test">Test</option>
                        <option value="appointment">Appointment</option>
                        <option value="procedure">Procedure</option>
                        <option value="medicine">Medicine</option>
                        <option value="follow_up">Follow-up</option>
                      </Select>
                    </Field>
                    <Field label="Estimate" htmlFor="item-cost">
                      <Input id="item-cost" value={item.estimated_cost} inputMode="numeric" placeholder="₹"
                             onChange={(event) => setItem((prev) => ({ ...prev, estimated_cost: event.target.value }))} />
                    </Field>
                    <Field label="Due" htmlFor="item-date">
                      <Input id="item-date" type="date" value={item.due_date}
                             onChange={(event) => setItem((prev) => ({ ...prev, due_date: event.target.value }))} />
                    </Field>
                    <Button type="button" onClick={addItem} disabled={item.title.trim().length < 2}>Add</Button>
                  </div>
                </div>
              </Card>
            </>
          ) : (
            !loading && (
              <Card className="p-6">
                <EmptyState title="Create your first plan"
                            body="Give it a name and an optional budget. You can add tests and appointments right away." />
              </Card>
            )
          )}

          {loading && <Skeleton className="h-40 w-full" />}
        </div>

        <div className="space-y-4">
          <Card className="p-4 sm:p-5">
            <h3 className="text-[13px] font-medium">Record an expense</h3>
            <div className="mt-3 space-y-2.5">
              <Input aria-label="Expense description" placeholder="What did you pay for?" value={expense.label}
                     onChange={(event) => setExpense((prev) => ({ ...prev, label: event.target.value }))} />
              <div className="grid grid-cols-2 gap-2">
                <Input aria-label="Expense amount in rupees" placeholder="Amount ₹" inputMode="numeric" value={expense.amount}
                       onChange={(event) => setExpense((prev) => ({ ...prev, amount: event.target.value }))} />
                <Select aria-label="Expense category" value={expense.category}
                        onChange={(event) => setExpense((prev) => ({ ...prev, category: event.target.value }))}>
                  <option value="diagnostics">Diagnostics</option>
                  <option value="consultation">Consultation</option>
                  <option value="procedure">Procedure</option>
                  <option value="medicines">Medicines</option>
                  <option value="transport">Transport</option>
                </Select>
              </div>
              <Button type="button" size="sm" onClick={addExpense}
                      disabled={expense.label.trim().length < 2 || !expense.amount}>Add expense</Button>
            </div>
            {expenses.length > 0 && (
              <ul className="mt-3 divide-y divide-line">
                {expenses.map((entry) => (
                  <li key={entry.id} className="flex items-center justify-between gap-2 py-2 text-[12px]">
                    <span className="min-w-0 truncate text-muted">{entry.label}</span>
                    <div className="flex shrink-0 items-center gap-2">
                      <span className="tabular font-medium">{money(entry.amount)}</span>
                      <button
                        type="button"
                        onClick={() => void deleteExpense(entry.id)}
                        aria-label={`Delete expense ${entry.label}`}
                        className="rounded px-1.5 py-0.5 text-[11px] font-medium text-alert hover:bg-alert-soft focus-ring"
                      >
                        Delete
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card id="appointments" className="scroll-mt-24 p-4 sm:p-5">
            <h3 className="text-[13.5px] font-semibold text-ink">Appointments &amp; reminders</h3>
            <p className="mt-1 text-[11.5px] leading-relaxed text-muted">
              A reminder is a personal note for you. It does not reserve a slot, and PulseLine never tells a
              provider you are coming.
            </p>
            <div className="mt-3 space-y-2.5">
              <Input aria-label="Reminder title" placeholder="e.g. MRI brain plain" value={appointment.title}
                     onChange={(event) => setAppointment((prev) => ({ ...prev, title: event.target.value }))} />
              <div className="grid grid-cols-2 gap-2">
                <Input type="datetime-local" aria-label="Reminder date and time" value={appointment.when}
                       onChange={(event) => setAppointment((prev) => ({ ...prev, when: event.target.value }))} />
                <Input aria-label="Estimated cost in rupees" placeholder="Est. ₹" inputMode="numeric" value={appointment.cost}
                       onChange={(event) => setAppointment((prev) => ({ ...prev, cost: event.target.value }))} />
              </div>
              <Button type="button" size="sm" onClick={addAppointment}
                      disabled={appointment.title.trim().length < 2 || !appointment.when}>
                Add reminder
              </Button>
            </div>
            {appointments.length > 0 && (
              <ul className="mt-3 divide-y divide-line">
                {appointments.map((entry) => (
                  <li key={entry.id} className="flex flex-wrap items-start justify-between gap-2 py-2.5">
                    <div className="min-w-0">
                      <p className={cx("text-[12.5px] font-medium text-ink", entry.status === "cancelled" && "line-through text-muted")}>
                        {entry.title}
                      </p>
                      <p className="text-[11px] text-muted">
                        {new Date(entry.scheduled_for).toLocaleString("en-IN", {
                          day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit",
                        })} · {entry.status === "scheduled" ? "reminder set" : entry.status}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      {entry.status === "scheduled" && (
                        <button
                          type="button"
                          onClick={() => void updateAppointmentStatus(entry.id, "completed")}
                          className="rounded px-2 py-1 text-[11px] font-medium text-accent hover:bg-accent-soft focus-ring"
                        >
                          Done
                        </button>
                      )}
                      {entry.status === "scheduled" && (
                        <button
                          type="button"
                          onClick={() => void updateAppointmentStatus(entry.id, "cancelled")}
                          className="rounded px-2 py-1 text-[11px] font-medium text-muted hover:bg-canvas focus-ring"
                        >
                          Cancel
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => void deleteAppointment(entry.id)}
                        aria-label={`Delete reminder ${entry.title}`}
                        className="rounded px-2 py-1 text-[11px] font-medium text-alert hover:bg-alert-soft focus-ring"
                      >
                        Delete
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
