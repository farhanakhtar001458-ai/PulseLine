"use client";

import { useEffect, useState } from "react";
import {
  Badge,
  Button,
  Card,
  DataNote,
  ErrorNote,
  Field,
  Input,
  PageHeader,
  Select,
  Textarea,
} from "@/components/ui";
import FamilySection from "@/components/FamilySection";
import { api, ApiError, setTokens } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { User } from "@/lib/types";

type Profile = {
  date_of_birth: string | null;
  sex: string | null;
  blood_group: string | null;
  height_cm: number | string | null;
  weight_kg: number | string | null;
  allergies: string | null;
  conditions: string | null;
  medications: string | null;
  emergency_contact_name: string | null;
  emergency_contact_phone: string | null;
};

type Consent = { consent_type: string; granted: boolean; policy_version: string; updated_at: string };

const CONSENT_COPY: Record<string, string> = {
  ai_processing: "Use AI features (assistant, voice transcription, summaries)",
  report_analysis: "Analyse uploaded medical reports with OCR and summarisation",
  data_sharing: "Share de-identified data with research partners (off by default)",
  analytics: "Include my usage in aggregate product analytics",
};

export default function ProfilePage() {
  const { user, logout, setUser } = useAuth();
  const [profile, setProfile] = useState<Profile>({
    date_of_birth: "",
    sex: "",
    blood_group: "",
    height_cm: "",
    weight_kg: "",
    allergies: "",
    conditions: "",
    medications: "",
    emergency_contact_name: "",
    emergency_contact_phone: "",
  });
  const [consents, setConsents] = useState<Consent[]>([]);
  const [accountName, setAccountName] = useState(user?.full_name || "");
  const [accountPhone, setAccountPhone] = useState(user?.phone || "");
  const [accountLang, setAccountLang] = useState(user?.preferred_language || "en");
  const [accountSaved, setAccountSaved] = useState(false);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [pwSaved, setPwSaved] = useState(false);

  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState("");

  useEffect(() => {
    if (user) {
      setAccountName(user.full_name || "");
      setAccountPhone(user.phone || "");
      setAccountLang(user.preferred_language || "en");
    }
  }, [user]);

  useEffect(() => {
    api<Profile | null>("/users/me/health-profile")
      .then((data) => {
        if (!data) return;
        setProfile((prev) => ({
          ...prev,
          ...data,
          height_cm: data.height_cm ?? "",
          weight_kg: data.weight_kg ?? "",
        }));
      })
      .catch(() => undefined);
    api<{ consents: Consent[] }>("/users/me/consents")
      .then((data) => setConsents(data.consents))
      .catch(() => undefined);
  }, []);

  async function saveAccount() {
    setError(null);
    try {
      const updated = await api<User>("/users/me", {
        method: "PATCH",
        body: {
          full_name: accountName.trim(),
          phone: accountPhone.trim() || null,
          preferred_language: accountLang,
        },
      });
      setUser(updated);
      setAccountSaved(true);
      window.setTimeout(() => setAccountSaved(false), 2200);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update your account details");
    }
  }

  async function handleChangePassword() {
    setError(null);
    setPwSaved(false);
    try {
      await api("/auth/change-password", {
        method: "POST",
        body: { current_password: currentPassword, new_password: newPassword },
      });
      setCurrentPassword("");
      setNewPassword("");
      setPwSaved(true);
      window.setTimeout(() => setPwSaved(false), 3000);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not change your password");
    }
  }

  async function saveProfile() {
    setError(null);
    const parsedHeight =
      profile.height_cm === "" || profile.height_cm === null ? null : Number(profile.height_cm);
    const parsedWeight =
      profile.weight_kg === "" || profile.weight_kg === null ? null : Number(profile.weight_kg);
    try {
      await api("/users/me/health-profile", {
        method: "PUT",
        body: {
          ...profile,
          height_cm: parsedHeight !== null && Number.isFinite(parsedHeight) ? parsedHeight : null,
          weight_kg: parsedWeight !== null && Number.isFinite(parsedWeight) ? parsedWeight : null,
          date_of_birth: profile.date_of_birth || null,
        },
      });
      setSaved(true);
      window.setTimeout(() => setSaved(false), 2000);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save your profile");
    }
  }

  async function toggleConsent(type: string, granted: boolean) {
    setError(null);
    try {
      await api("/users/me/consents", { method: "POST", body: { consent_type: type, granted } });
      const data = await api<{ consents: Consent[] }>("/users/me/consents");
      setConsents(data.consents);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update consent");
    }
  }

  async function deleteAccount() {
    setError(null);
    try {
      await api("/users/me", { method: "DELETE" });
      setTokens(null);
      setUser(null);
      window.location.href = "/";
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the account");
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: "PulseLine", href: "/app" }, { label: "Support" }, { label: "Profile & privacy" }]}
        eyebrow="Support"
        title="Profile, consent and privacy"
        description="Health details are optional and only used to personalise navigation. Consent changes are recorded in an audit trail you can read."
      />

      <ErrorNote message={error} />

      <div className="grid gap-5 lg:grid-cols-[1.3fr_1fr]">
        <div className="space-y-4">
          <Card className="p-4 sm:p-5">
            <h2 className="text-[13.5px] font-semibold text-ink">Account details</h2>
            <p className="mt-0.5 text-[11.5px] text-muted">{user?.email} · role {user?.role}</p>
            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              <Field label="Full name" htmlFor="acct-name">
                <Input
                  id="acct-name"
                  value={accountName}
                  onChange={(e) => setAccountName(e.target.value)}
                />
              </Field>
              <Field label="Phone (optional)" htmlFor="acct-phone">
                <Input
                  id="acct-phone"
                  type="tel"
                  value={accountPhone}
                  onChange={(e) => setAccountPhone(e.target.value)}
                />
              </Field>
              <Field label="Preferred language" htmlFor="acct-lang">
                <Select
                  id="acct-lang"
                  value={accountLang}
                  onChange={(e) => setAccountLang(e.target.value)}
                >
                  <option value="en">English</option>
                  <option value="hi">हिंदी (Hindi)</option>
                  <option value="hinglish">Hinglish</option>
                </Select>
              </Field>
            </div>
            <div className="mt-4 flex items-center gap-3">
              <Button type="button" onClick={saveAccount} disabled={accountName.trim().length < 2}>
                Update account
              </Button>
              {accountSaved && <Badge tone="accent">Updated</Badge>}
            </div>
          </Card>

          <Card className="p-4 sm:p-5">
            <h2 className="text-[13.5px] font-semibold text-ink">Health profile</h2>
            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              <Field label="Date of birth" htmlFor="dob">
                <Input
                  id="dob"
                  type="date"
                  value={profile.date_of_birth || ""}
                  onChange={(event) => setProfile((prev) => ({ ...prev, date_of_birth: event.target.value }))}
                />
              </Field>
              <Field label="Sex" htmlFor="sex">
                <Select
                  id="sex"
                  value={profile.sex || ""}
                  onChange={(event) => setProfile((prev) => ({ ...prev, sex: event.target.value }))}
                >
                  <option value="">Prefer not to say</option>
                  <option value="female">Female</option>
                  <option value="male">Male</option>
                  <option value="other">Other</option>
                </Select>
              </Field>
              <Field label="Blood group" htmlFor="blood">
                <Select
                  id="blood"
                  value={profile.blood_group || ""}
                  onChange={(event) => setProfile((prev) => ({ ...prev, blood_group: event.target.value }))}
                >
                  <option value="">Unknown</option>
                  {["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"].map((group) => (
                    <option key={group} value={group}>{group}</option>
                  ))}
                </Select>
              </Field>
              <Field label="Emergency contact name" htmlFor="ec-name">
                <Input
                  id="ec-name"
                  value={profile.emergency_contact_name || ""}
                  onChange={(event) => setProfile((prev) => ({ ...prev, emergency_contact_name: event.target.value }))}
                />
              </Field>
              <Field label="Emergency contact phone" htmlFor="ec">
                <Input
                  id="ec"
                  type="tel"
                  value={profile.emergency_contact_phone || ""}
                  onChange={(event) => setProfile((prev) => ({ ...prev, emergency_contact_phone: event.target.value }))}
                />
              </Field>
              <div className="grid grid-cols-2 gap-2">
                <Field label="Height (cm)" htmlFor="height">
                  <Input
                    id="height"
                    type="number"
                    step="0.1"
                    min="30"
                    max="250"
                    value={profile.height_cm ?? ""}
                    onChange={(event) => setProfile((prev) => ({ ...prev, height_cm: event.target.value }))}
                  />
                </Field>
                <Field label="Weight (kg)" htmlFor="weight">
                  <Input
                    id="weight"
                    type="number"
                    step="0.1"
                    min="2"
                    max="400"
                    value={profile.weight_kg ?? ""}
                    onChange={(event) => setProfile((prev) => ({ ...prev, weight_kg: event.target.value }))}
                  />
                </Field>
              </div>
            </div>
            <div className="mt-3 space-y-3">
              <Field label="Allergies" htmlFor="allergies">
                <Textarea
                  id="allergies"
                  value={profile.allergies || ""}
                  onChange={(event) => setProfile((prev) => ({ ...prev, allergies: event.target.value }))}
                />
              </Field>
              <Field label="Ongoing conditions" htmlFor="conditions">
                <Textarea
                  id="conditions"
                  value={profile.conditions || ""}
                  onChange={(event) => setProfile((prev) => ({ ...prev, conditions: event.target.value }))}
                />
              </Field>
              <Field label="Current medications" htmlFor="medications">
                <Textarea
                  id="medications"
                  value={profile.medications || ""}
                  onChange={(event) => setProfile((prev) => ({ ...prev, medications: event.target.value }))}
                />
              </Field>
            </div>
            <div className="mt-4 flex items-center gap-3">
              <Button type="button" onClick={saveProfile}>Save profile</Button>
              {saved && <Badge tone="accent">Saved</Badge>}
            </div>
          </Card>
        </div>

        <div className="space-y-4">
          <Card id="privacy" className="scroll-mt-24 p-4 sm:p-5">
            <h2 className="text-[13.5px] font-semibold text-ink">Consent &amp; privacy</h2>
            <ul className="mt-3 space-y-3">
              {Object.entries(CONSENT_COPY).map(([type, copy]) => {
                const current = consents.find((item) => item.consent_type === type);
                const granted = current?.granted ?? false;
                return (
                  <li key={type} className="flex items-start justify-between gap-3">
                    <div>
                      <p className="text-[12px] leading-relaxed text-ink">{copy}</p>
                      <p className="text-[10.5px] text-muted">
                        policy {current?.policy_version || "2026-12"} · {granted ? "granted" : "not granted"}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => toggleConsent(type, !granted)}
                      className={`mt-1 h-6 w-10 shrink-0 rounded-full border transition-colors focus-ring ${
                        granted ? "border-accent bg-accent" : "border-line bg-canvas"
                      }`}
                      role="switch"
                      aria-checked={granted}
                      aria-label={copy}
                    >
                      <span
                        className={`block h-4 w-4 rounded-full bg-white shadow transition-transform ${
                          granted ? "translate-x-[18px]" : "translate-x-[3px]"
                        }`}
                      />
                    </button>
                  </li>
                );
              })}
            </ul>
            <div className="mt-4">
              <DataNote>
                Withdrawing consent stops future AI processing; already-generated summaries remain in your
                account until you delete them.
              </DataNote>
            </div>
          </Card>

          <Card className="p-4 sm:p-5">
            <h2 className="text-[13.5px] font-semibold text-ink">Security &amp; password</h2>
            <div className="mt-3 space-y-3">
              <Field label="Current password" htmlFor="pw-current">
                <Input
                  id="pw-current"
                  type="password"
                  autoComplete="current-password"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                />
              </Field>
              <Field label="New password (8+ chars, letter & number)" htmlFor="pw-new">
                <Input
                  id="pw-new"
                  type="password"
                  autoComplete="new-password"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                />
              </Field>
              <div className="flex items-center gap-3">
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={!currentPassword || newPassword.length < 8}
                  onClick={handleChangePassword}
                >
                  Change password
                </Button>
                {pwSaved && <Badge tone="accent">Password updated</Badge>}
              </div>
            </div>
          </Card>

          <Card className="p-4 sm:p-5">
            <h2 className="text-[13.5px] font-semibold text-ink">Delete account</h2>
            <div className="mt-2 space-y-2.5">
              <p className="text-[11.5px] leading-relaxed text-muted">
                Deleting your account permanently removes plans, appointments, reports, conversations,
                predictions and expenses, and anonymises feedback. Audit logs retain only a one-way digest.
              </p>
              <Input
                aria-label='Type "DELETE" to confirm account deletion'
                placeholder='Type "DELETE" to confirm'
                value={confirmDelete}
                onChange={(event) => setConfirmDelete(event.target.value)}
              />
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="danger"
                  size="sm"
                  disabled={confirmDelete !== "DELETE"}
                  onClick={deleteAccount}
                >
                  Delete my account
                </Button>
                <Button type="button" variant="secondary" size="sm" onClick={logout}>
                  Sign out
                </Button>
              </div>
            </div>
          </Card>
        </div>
      </div>

      <FamilySection />
    </div>
  );
}
