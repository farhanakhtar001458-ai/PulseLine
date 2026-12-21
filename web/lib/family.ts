import { api } from "./api";

/**
 * Family sharing — typed helpers over the real API client.
 *
 * The backend is read-only by design: an owner grants a relative permission to *view* their
 * reports, plans and appointments. Nothing here can write to another account's records.
 */

export type FamilyPermissions = {
  can_view_reports: boolean;
  can_view_plans: boolean;
  can_view_appointments: boolean;
};

export type FamilyMember = FamilyPermissions & {
  /** Link row id — the handle used for permission updates and removal. */
  link_id: string;
  /** The other person's user id — the handle used for the shared-data viewer. */
  user_id: string;
  full_name: string;
  email: string;
  since: string;
};

export type FamilyOverview = {
  members: FamilyMember[];
  shared_with_me: FamilyMember[];
};

export type PendingInvite = {
  id: string;
  email: string;
  created_at: string;
  expires_at: string;
  expired: boolean;
  accepted: boolean;
};

export type InvitesResponse = {
  invites: PendingInvite[];
  expires_in_days: number;
  note: string;
};

export type FamilyInviteCreated = {
  invite_id: string;
  email: string;
  /** Shown once. The server stores only a digest, so this cannot be retrieved again. */
  token: string;
  invite_path: string;
  expires_at: string;
  note: string;
};

export type FamilyAcceptResult = {
  /** `created` means a new account was made and `tokens` is present; `linked` means an existing session was used. */
  status: "created" | "linked";
  user: { id: string; email: string; full_name: string; role: string };
  owner: { id: string; email: string; full_name: string; role: string };
  permissions: FamilyPermissions;
  tokens: { access_token: string; refresh_token: string; expires_in: number } | null;
};

export type SharedOwner = { user_id: string; full_name: string };

export type SharedReport = {
  id: string;
  filename: string;
  status: string;
  content_type: string;
  ocr_engine: string | null;
  created_at: string;
};

export type SharedPlanItem = {
  id: string;
  plan_id: string;
  kind: string;
  title: string;
  due_date: string | null;
  estimated_cost: number | null;
  actual_cost: number | null;
  status: string;
  notes: string | null;
};

export type SharedPlan = {
  id: string;
  title: string;
  description: string | null;
  budget: number | null;
  currency: string;
  status: string;
  start_date: string | null;
  end_date: string | null;
  created_at: string;
  items: SharedPlanItem[];
  totals: {
    items: number;
    estimated: number;
    actual: number;
    budget: number | null;
    remaining: number | null;
    progress_percent: number | null;
    currency: string;
  } | null;
};

export type SharedAppointment = {
  id: string;
  title: string;
  scheduled_for: string;
  status: string;
  notes: string | null;
  estimated_cost: number | null;
  actual_cost: number | null;
  created_at: string;
};

export type SharedEnvelope = { owner: SharedOwner; read_only: true; shared: true };

export const getFamily = () => api<FamilyOverview>("/family");

export const getInvites = () => api<InvitesResponse>("/family/invites");

export const sendInvite = (email: string) =>
  api<FamilyInviteCreated>("/family/invites", { method: "POST", body: { email } });

export const revokeInvite = (id: string) =>
  api<void>(`/family/invites/${id}`, { method: "DELETE" });

export const setPermissions = (linkId: string, permissions: FamilyPermissions) =>
  api<FamilyMember>(`/family/members/${linkId}`, { method: "PATCH", body: permissions });

export const removeMember = (linkId: string) =>
  api<void>(`/family/members/${linkId}`, { method: "DELETE" });

export const acceptInvite = (body: { token: string; full_name?: string; password?: string }) =>
  api<FamilyAcceptResult>("/family/invites/accept", { method: "POST", body });

export const getSharedReports = (ownerId: string) =>
  api<SharedEnvelope & { reports: SharedReport[] }>(`/family/shared/${ownerId}/reports`);

export const getSharedPlans = (ownerId: string) =>
  api<SharedEnvelope & { plans: SharedPlan[] }>(`/family/shared/${ownerId}/plans`);

export const getSharedAppointments = (ownerId: string) =>
  api<SharedEnvelope & { appointments: SharedAppointment[] }>(
    `/family/shared/${ownerId}/appointments`
  );

/** Password rule used by the accept-invite form, mirroring the backend validator. */
export function passwordProblem(value: string): string | null {
  if (value.length < 8) return "Use at least 8 characters";
  if (!/[A-Za-z]/.test(value)) return "Add at least one letter";
  if (!/\d/.test(value)) return "Add at least one number";
  return null;
}

export const PERMISSION_LABELS = [
  { key: "can_view_reports", label: "Reports", hint: "Lab reports and summaries" },
  { key: "can_view_plans", label: "Plans", hint: "Care plans and budgets" },
  { key: "can_view_appointments", label: "Appointments", hint: "Upcoming and past visits" },
] as const;
