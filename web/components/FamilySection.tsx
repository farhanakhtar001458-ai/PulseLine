"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Badge,
  Button,
  DataNote,
  EmptyState,
  ErrorNote,
  Field,
  Input,
  Skeleton,
  cx,
} from "@/components/ui";
import { ApiError } from "@/lib/api";
import {
  FamilyMember,
  FamilyOverview,
  FamilyPermissions,
  PendingInvite,
  PERMISSION_LABELS,
  getFamily,
  getInvites,
  removeMember,
  revokeInvite,
  sendInvite,
  setPermissions,
} from "@/lib/family";

/* ------------------------------------------------------------------ icons (lucide geometry) */

type IconProps = { className?: string };

const iconBase = {
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.9,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  "aria-hidden": true,
};

function IconUserPlus({ className = "h-4 w-4" }: IconProps) {
  return (
    <svg {...iconBase} className={className}>
      <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
      <circle cx="9" cy="7" r="4" />
      <path d="M19 8v6M22 11h-6" />
    </svg>
  );
}

function IconCopy({ className = "h-4 w-4" }: IconProps) {
  return (
    <svg {...iconBase} className={className}>
      <rect x="9" y="9" width="12" height="12" rx="2" />
      <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
    </svg>
  );
}

function IconCheck({ className = "h-4 w-4" }: IconProps) {
  return (
    <svg {...iconBase} className={className}>
      <path d="m20 6-11 11-5-5" />
    </svg>
  );
}

function IconWhatsApp({ className = "h-4 w-4" }: IconProps) {
  return (
    <svg {...iconBase} className={className}>
      <path d="M21 11.5a8.5 8.5 0 0 1-12.6 7.4L3 21l2.2-5.3A8.5 8.5 0 1 1 21 11.5Z" />
      <path d="M8.5 9.5c.5 2.4 2.6 4.5 5 5l1-1.4 2 .8v1.6c0 .6-.5 1-1.1 1A8 8 0 0 1 7.4 8.6c0-.6.4-1 1-1h1.6l.8 2-1.3 1" />
    </svg>
  );
}

function IconTrash({ className = "h-4 w-4" }: IconProps) {
  return (
    <svg {...iconBase} className={className}>
      <path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
      <path d="M10 11v6M14 11v6" />
    </svg>
  );
}

function IconUsers({ className = "h-5 w-5" }: IconProps) {
  return (
    <svg {...iconBase} className={className}>
      <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
      <circle cx="9" cy="7" r="4" />
      <path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13A4 4 0 0 1 16 11" />
    </svg>
  );
}

function IconShield({ className = "h-4 w-4" }: IconProps) {
  return (
    <svg {...iconBase} className={className}>
      <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z" />
      <path d="m9 12 2 2 4-4" />
    </svg>
  );
}

function IconArrowRight({ className = "h-4 w-4" }: IconProps) {
  return (
    <svg {...iconBase} className={className}>
      <path d="M5 12h14M13 6l6 6-6 6" />
    </svg>
  );
}

function IconRefresh({ className = "h-4 w-4" }: IconProps) {
  return (
    <svg {...iconBase} className={className}>
      <path d="M21 12a9 9 0 1 1-3-6.7L21 8" />
      <path d="M21 3v5h-5" />
    </svg>
  );
}

/** Single-layer frosted card: one crisp edge, one soft directional rim highlight. */
const surface =
  "rounded-[20px] border border-line bg-surface shadow-[inset_0_1px_0_rgba(255,255,255,0.9),0_1px_2px_rgba(23,43,50,0.05)]";

function friendly(error: unknown, fallback: string) {
  return error instanceof ApiError ? error.message : fallback;
}

/* ------------------------------------------------------------------------ switch */

function PermissionSwitch({
  id,
  label,
  hint,
  checked,
  saving,
  onChange,
}: {
  id: string;
  label: string;
  hint: string;
  checked: boolean;
  saving: boolean;
  onChange: (next: boolean) => void;
}) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-xl border border-line bg-canvas px-3 py-2">
      <div className="min-w-0">
        <label htmlFor={id} className="block text-[12.5px] font-semibold text-ink">
          {label}
        </label>
        <p className="text-[11px] leading-snug text-muted">{hint}</p>
      </div>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={`${label} access${saving ? " (saving)" : ""}`}
        aria-busy={saving || undefined}
        disabled={saving}
        onClick={() => onChange(!checked)}
        className="flex h-11 w-12 shrink-0 items-center justify-center rounded-full focus-ring disabled:cursor-progress"
      >
        <span
          className={cx(
            "relative block h-6 w-11 rounded-full border transition-colors",
            checked ? "border-accent bg-accent" : "border-line bg-surface",
            saving && "opacity-70"
          )}
        >
          <span
            className={cx(
              "absolute top-[3px] block h-4 w-4 rounded-full bg-white shadow-[0_1px_2px_rgba(13,45,51,0.35)] transition-transform",
              checked ? "left-[25px]" : "left-[3px]"
            )}
          />
        </span>
      </button>
    </div>
  );
}

/* --------------------------------------------------------------------- section */

export default function FamilySection() {
  const [family, setFamily] = useState<FamilyOverview | null>(null);
  const [invites, setInvites] = useState<PendingInvite[]>([]);
  const [expiresInDays, setExpiresInDays] = useState(7);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [email, setEmail] = useState("");
  const [inviting, setInviting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [inviteLink, setInviteLink] = useState<string | null>(null);
  const [inviteEmail, setInviteEmail] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const [savingLink, setSavingLink] = useState<string | null>(null);
  const [rowBusy, setRowBusy] = useState<string | null>(null);
  const [rowError, setRowError] = useState<string | null>(null);
  const [confirmRemove, setConfirmRemove] = useState<string | null>(null);
  const [confirmRevoke, setConfirmRevoke] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoadError(null);
    try {
      const [overview, pending] = await Promise.all([getFamily(), getInvites()]);
      setFamily(overview);
      setInvites(pending.invites);
      setExpiresInDays(pending.expires_in_days);
    } catch (error) {
      setLoadError(friendly(error, "Could not load your family sharing settings."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const pendingCount = useMemo(
    () => invites.filter((invite) => !invite.expired && !invite.accepted).length,
    [invites]
  );

  async function onInvite(event: React.FormEvent) {
    event.preventDefault();
    const target = email.trim();
    if (!target) return;
    setFormError(null);
    setInviting(true);
    setCopied(false);
    try {
      const created = await sendInvite(target);
      // Kept in component state only: the token is never written to storage.
      setInviteLink(`${window.location.origin}${created.invite_path}`);
      setInviteEmail(created.email);
      setEmail("");
      await load();
    } catch (error) {
      setInviteLink(null);
      setFormError(friendly(error, "Could not create the invitation. Please retry."));
    } finally {
      setInviting(false);
    }
  }

  async function copyLink() {
    if (!inviteLink) return;
    try {
      await navigator.clipboard.writeText(inviteLink);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2200);
    } catch {
      // Clipboard can be blocked (insecure context). Select the text so it can still be copied.
      const field = document.getElementById("family-invite-link") as HTMLInputElement | null;
      field?.select();
      setFormError("Your browser blocked clipboard access — the link is selected, copy it manually.");
    }
  }

  async function togglePermission(member: FamilyMember, key: keyof FamilyPermissions) {
    const next = !member[key];
    setRowError(null);
    setSavingLink(member.link_id);
    // Optimistic: flip immediately, roll back if the server refuses.
    setFamily((current) =>
      current
        ? {
            ...current,
            members: current.members.map((row) =>
              row.link_id === member.link_id ? { ...row, [key]: next } : row
            ),
          }
        : current
    );
    try {
      const updated = await setPermissions(member.link_id, {
        can_view_reports: key === "can_view_reports" ? next : member.can_view_reports,
        can_view_plans: key === "can_view_plans" ? next : member.can_view_plans,
        can_view_appointments:
          key === "can_view_appointments" ? next : member.can_view_appointments,
      });
      setFamily((current) =>
        current
          ? { ...current, members: current.members.map((row) => (row.link_id === updated.link_id ? updated : row)) }
          : current
      );
    } catch (error) {
      setFamily((current) =>
        current
          ? {
              ...current,
              members: current.members.map((row) =>
                row.link_id === member.link_id ? { ...row, [key]: member[key] } : row
              ),
            }
          : current
      );
      setRowError(friendly(error, "Could not save that permission change."));
    } finally {
      setSavingLink(null);
    }
  }

  async function onRemove(member: FamilyMember) {
    setRowError(null);
    setRowBusy(member.link_id);
    try {
      await removeMember(member.link_id);
      setFamily((current) =>
        current
          ? { ...current, members: current.members.filter((row) => row.link_id !== member.link_id) }
          : current
      );
      setConfirmRemove(null);
    } catch (error) {
      setRowError(friendly(error, "Could not remove that family member."));
    } finally {
      setRowBusy(null);
    }
  }

  async function onRevoke(invite: PendingInvite) {
    setRowError(null);
    setRowBusy(invite.id);
    try {
      await revokeInvite(invite.id);
      setInvites((current) => current.filter((row) => row.id !== invite.id));
      setConfirmRevoke(null);
    } catch (error) {
      setRowError(friendly(error, "Could not revoke that invitation."));
    } finally {
      setRowBusy(null);
    }
  }

  const whatsappUrl = inviteLink
    ? `https://wa.me/?text=${encodeURIComponent(
        `Join my family group on PulseLine so you can view my reports, plans and appointments: ${inviteLink}`
      )}`
    : undefined;

  return (
    <section id="family" aria-labelledby="family-heading" className="scroll-mt-24 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="family-heading" className="font-display text-[19px] font-semibold tracking-[-0.02em] text-ink">
            Family sharing
          </h2>
          <p className="mt-1 max-w-2xl text-[13px] leading-relaxed text-muted">
            Invite a relative to <strong className="font-semibold text-ink">view</strong> your reports, care
            plans and appointments. They get their own PulseLine account, keep ownership of their own
            data, and can never edit or delete yours.
          </p>
        </div>
        <Badge tone="accent" dot>
          Read-only sharing
        </Badge>
      </div>

      <ErrorNote message={loadError} />
      {loadError && (
        <div>
          <Button variant="secondary" size="sm" onClick={() => void load()}>
            <IconRefresh /> Retry
          </Button>
        </div>
      )}

      {/* ------------------------------------------------------------ invite form */}
      <div className={cx("p-4 sm:p-5", surface)}>
        <form onSubmit={onInvite} className="flex flex-col gap-3 sm:flex-row sm:items-end" noValidate>
          <Field
            label="Relative's email"
            htmlFor="family-email"
            hint="They will get a single-use link valid for 7 days."
            className="flex-1"
          >
            <Input
              id="family-email"
              type="email"
              required
              autoComplete="email"
              inputMode="email"
              placeholder="name@example.com"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              disabled={inviting}
            />
          </Field>
          <Button type="submit" disabled={inviting || !email.trim()} className="h-11 shrink-0">
            <IconUserPlus />
            {inviting ? "Creating link…" : "Add Family Member"}
          </Button>
        </form>
        <ErrorNote message={formError} />

        {pendingCount > 0 && (
          <p className="mt-3 text-[11.5px] text-muted">
            {pendingCount} invitation{pendingCount === 1 ? "" : "s"} waiting to be accepted.
          </p>
        )}

        {/* -------------------------------------------------- one-time invite link */}
        {inviteLink && (
          <div
            role="status"
            className="mt-4 rounded-2xl border border-mint/30 bg-mint-soft p-3.5 sm:p-4"
          >
            <div className="flex items-start gap-2.5">
              <span className="mt-0.5 text-mint">
                <IconShield />
              </span>
              <div className="min-w-0">
                <p className="text-[13px] font-semibold text-[#0f5f42]">
                  Copy this link now — it is shown only once
                </p>
                <p className="mt-1 text-[12px] leading-relaxed text-[#1c5c46]">
                  Valid for {expiresInDays} days and usable a single time
                  {inviteEmail ? ` by ${inviteEmail}` : ""}. PulseLine stores only a digest, so this
                  link cannot be shown again. Send it the way you already talk to your family.
                </p>
              </div>
            </div>

            <div className="mt-3 flex flex-col gap-2">
              <label htmlFor="family-invite-link" className="sr-only">
                One-time invitation link
              </label>
              <input
                id="family-invite-link"
                readOnly
                value={inviteLink}
                onFocus={(event) => event.currentTarget.select()}
                className="h-11 w-full rounded-xl border border-mint/30 bg-surface px-3 font-mono text-[12px] text-ink focus-ring"
              />
              <div className="flex flex-wrap gap-2">
                <Button type="button" variant="secondary" onClick={() => void copyLink()} className="h-11">
                  {copied ? <IconCheck /> : <IconCopy />}
                  {copied ? "Copied" : "Copy Link"}
                </Button>
                <a
                  href={whatsappUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex h-11 items-center gap-2 rounded-xl bg-mint px-4 text-[14px] font-semibold text-white transition-colors hover:bg-[#126d4b] focus-ring"
                >
                  <IconWhatsApp />
                  Share on WhatsApp
                </a>
              </div>
            </div>
          </div>
        )}
      </div>

      {loading ? (
        <div className="grid gap-4 lg:grid-cols-2">
          {[0, 1].map((key) => (
            <div key={key} className={cx("p-4 sm:p-5", surface)}>
              <Skeleton className="h-4 w-32" />
              <div className="mt-4 space-y-2">
                <Skeleton className="h-14 w-full" />
                <Skeleton className="h-14 w-full" />
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {/* ---------------------------------------------------------- members */}
          <div className={cx("p-4 sm:p-5", surface)}>
            <div className="flex items-center justify-between gap-2">
              <h3 className="flex items-center gap-2 text-[13.5px] font-semibold text-ink">
                <span className="text-accent-deep">
                  <IconUsers />
                </span>
                My family members
              </h3>
              <span className="text-[11.5px] text-muted">{family?.members.length ?? 0}</span>
            </div>
            <ErrorNote message={rowError} />

            {!family?.members.length ? (
              <div className="mt-3">
                <EmptyState
                  title="No one has access yet"
                  body="Invite a relative above. Access starts only after they open the link and accept."
                  icon={<IconUserPlus className="h-5 w-5" />}
                />
              </div>
            ) : (
              <ul className="mt-3 space-y-3">
                {family.members.map((member) => {
                  const busy = rowBusy === member.link_id;
                  return (
                    <li key={member.link_id} className="rounded-2xl border border-line bg-surface p-3.5">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="truncate text-[13px] font-semibold text-ink">{member.full_name}</p>
                          <p className="truncate text-[11.5px] text-muted">{member.email}</p>
                        </div>
                        {confirmRemove === member.link_id ? (
                          <div className="flex flex-wrap items-center gap-2">
                            <Button
                              variant="danger"
                              size="sm"
                              disabled={busy}
                              onClick={() => void onRemove(member)}
                            >
                              <IconTrash />
                              {busy ? "Removing…" : "Remove access"}
                            </Button>
                            <Button variant="ghost" size="sm" onClick={() => setConfirmRemove(null)}>
                              Keep
                            </Button>
                          </div>
                        ) : (
                          <Button
                            variant="ghost"
                            size="sm"
                            className="text-alert hover:bg-alert-soft hover:text-alert"
                            onClick={() => {
                              setRowError(null);
                              setConfirmRemove(member.link_id);
                            }}
                          >
                            <IconTrash />
                            Remove
                          </Button>
                        )}
                      </div>

                      <div className="mt-3 space-y-2">
                        {PERMISSION_LABELS.map((permission) => (
                          <PermissionSwitch
                            key={permission.key}
                            id={`${member.link_id}-${permission.key}`}
                            label={permission.label}
                            hint={permission.hint}
                            checked={Boolean(member[permission.key])}
                            saving={savingLink === member.link_id}
                            onChange={() => void togglePermission(member, permission.key)}
                          />
                        ))}
                      </div>
                      <p className="mt-2 text-[11px] text-muted">
                        Sharing since {new Date(member.since).toLocaleDateString("en-IN", {
                          day: "2-digit",
                          month: "short",
                          year: "numeric",
                        })}
                      </p>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          <div className="space-y-4">
            {/* ---------------------------------------------------- pending invites */}
            <div className={cx("p-4 sm:p-5", surface)}>
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-[13.5px] font-semibold text-ink">Pending invitations</h3>
                <span className="text-[11.5px] text-muted">{invites.length}</span>
              </div>

              {!invites.length ? (
                <div className="mt-3">
                  <EmptyState
                    title="No invitations out"
                    body="Every invitation you send appears here until it is accepted, expires or is revoked."
                  />
                </div>
              ) : (
                <ul className="mt-3 space-y-2">
                  {invites.map((invite) => {
                    const busy = rowBusy === invite.id;
                    return (
                      <li
                        key={invite.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-canvas px-3 py-2.5"
                      >
                        <div className="min-w-0">
                          <p className="truncate text-[12.5px] font-medium text-ink">{invite.email}</p>
                          <p className="text-[11px] text-muted">
                            {invite.accepted
                              ? "Accepted"
                              : invite.expired
                              ? `Expired ${new Date(invite.expires_at).toLocaleDateString("en-IN")}`
                              : `Expires ${new Date(invite.expires_at).toLocaleDateString("en-IN", {
                                  day: "2-digit",
                                  month: "short",
                                  year: "numeric",
                                })}`}
                          </p>
                        </div>
                        <div className="flex flex-wrap items-center gap-2">
                          {invite.expired && !invite.accepted && <Badge tone="warning">Expired</Badge>}
                          {invite.accepted && <Badge tone="success">Accepted</Badge>}
                          {!invite.accepted && !invite.expired && (
                            confirmRevoke === invite.id ? (
                              <>
                                <Button variant="danger" size="sm" disabled={busy} onClick={() => void onRevoke(invite)}>
                                  {busy ? "Revoking…" : "Confirm revoke"}
                                </Button>
                                <Button variant="ghost" size="sm" onClick={() => setConfirmRevoke(null)}>
                                  Cancel
                                </Button>
                              </>
                            ) : (
                              <Button
                                variant="ghost"
                                size="sm"
                                className="text-alert hover:bg-alert-soft hover:text-alert"
                                onClick={() => {
                                  setRowError(null);
                                  setConfirmRevoke(invite.id);
                                }}
                              >
                                Revoke
                              </Button>
                            )
                          )}
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>

            {/* ---------------------------------------------------- shared with me */}
            <div className={cx("p-4 sm:p-5", surface)}>
              <h3 className="text-[13.5px] font-semibold text-ink">Shared with me</h3>
              {!family?.shared_with_me.length ? (
                <div className="mt-3">
                  <EmptyState
                    title="Nothing shared with you yet"
                    body="When a relative grants you access, their name appears here with a read-only view."
                  />
                </div>
              ) : (
                <ul className="mt-3 space-y-2">
                  {family.shared_with_me.map((owner) => {
                    const granted = PERMISSION_LABELS.filter((permission) => owner[permission.key]).map(
                      (permission) => permission.label.toLowerCase()
                    );
                    return (
                      <li key={owner.link_id}>
                        <Link
                          href={`/app/family/${owner.user_id}`}
                          className="flex min-h-[56px] items-center justify-between gap-3 rounded-xl border border-line bg-canvas px-3 py-2.5 transition-colors hover:border-accent/40 hover:bg-accent-soft/50 focus-ring"
                        >
                          <div className="min-w-0">
                            <p className="truncate text-[12.5px] font-semibold text-ink">{owner.full_name}</p>
                            <p className="truncate text-[11px] text-muted">
                              {granted.length ? `Can view ${granted.join(", ")}` : "No access granted yet"}
                            </p>
                          </div>
                          <span className="shrink-0 text-accent-deep">
                            <IconArrowRight />
                          </span>
                        </Link>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </div>
        </div>
      )}

      <div className="grid gap-3 sm:grid-cols-2">
        <DataNote>
          <strong className="font-semibold text-ink">One-way by design.</strong> You can see who has
          access and switch any data type off instantly — the change applies to their next request, not
          their next login.
        </DataNote>
        <DataNote>
          <strong className="font-semibold text-ink">Invitation links are single-use.</strong> Only a
          SHA-256 digest is stored, so a database read can never replay an invite. Revoke a link you
          shared by mistake.
        </DataNote>
      </div>
    </section>
  );
}
