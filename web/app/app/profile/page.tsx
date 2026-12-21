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

type Profile = {
  date_of_birth: string | null;
  sex: string | null;
  blood_group: string | null;
  height_cm: number | null;
  weight_kg: number | null;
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
  const { user, logout } = useAuth();
  const [profile, setProfile] = useState<Profile>({
    date_of_birth: "", sex: "", blood_group: "", height_cm: null, weight_kg: null,
    allergies: "", conditions: "", medications: "", emergency_contact_name: "", emergency_contact_phone: "",
  });
  const [consents, setConsents] = useState<Consent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState("");

  useEffect(() => {
    api<Profile | null>("/users/me/health-profile")
      .then((data) => data && setProfile({ ...profile, ...data }))
      .catch(() => undefined);
    api<{ consents: Consent[] }>("/users/me/consents").then((data) => setConsents(data.consents)).catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function saveProfile() {
    setError(null);
    try {
      await api("/users/me/health-profile", {
        method: "PUT",
        body: {
          ...profile,
          height_cm: profile.height_cm ? Number(profile.height_cm) : null,
          weight_kg: profile.weight_kg ? Number(profile.weight_kg) : null,
          date_of_birth: profile.date_of_birth || null,
        },
      });
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save your profile");
    }
  }

  async function toggleConsent(type: string, granted: boolean) {
    try {
      await api("/users/me/consents", { method: "POST", body: { consent_type: type, granted } });
      const data = await api<{ consents: Consent[] }>("/users/me/consents");
      setConsents(data.consents);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update consent");
    }
  }

  async function deleteAccount() {
    try {
      await api("/users/me", { method: "DELETE" });
      setTokens(null);
      await logout();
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
        <Card className="p-4 sm:p-5">
          <h2 className="text-[13.5px] font-semibold text-ink">Health profile</h2>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <Field label="Date of birth" htmlFor="dob">
              <Input id="dob" type="date" value={profile.date_of_birth || ""}
                     onChange={(event) => setProfile((prev) => ({ ...prev, date_of_birth: event.target.value }))} />
            </Field>
            <Field label="Sex" htmlFor="sex">
              <Select id="sex" value={profile.sex || ""}
                      onChange={(event) => setProfile((prev) => ({ ...prev, sex: event.target.value }))}>
                <option value="">Prefer not to say</option>
                <option value="female">Female</option>
                <option value="male">Male</option>
                <option value="other">Other</option>
              </Select>
            </Field>
            <Field label="Blood group" htmlFor="blood">
              <Select id="blood" value={profile.blood_group || ""}
                      onChange={(event) => setProfile((prev) => ({ ...prev, blood_group: event.target.value }))}>
                <option value="">Unknown</option>
                {["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"].map((group) => (
                  <option key={group} value={group}>{group}</option>
                ))}
              </Select>
            </Field>
            <Field label="Emergency contact phone" htmlFor="ec">
              <Input id="ec" value={profile.emergency_contact_phone || ""}
                     onChange={(event) => setProfile((prev) => ({ ...prev, emergency_contact_phone: event.target.value }))} />
            </Field>
            <Field label="Height (cm)" htmlFor="height">
              <Input id="height" inputMode="numeric" value={profile.height_cm ?? ""}
                     onChange={(event) => setProfile((prev) => ({ ...prev, height_cm: Number(event.target.value) || null }))} />
            </Field>
            <Field label="Weight (kg)" htmlFor="weight">
              <Input id="weight" inputMode="numeric" value={profile.weight_kg ?? ""}
                     onChange={(event) => setProfile((prev) => ({ ...prev, weight_kg: Number(event.target.value) || null }))} />
            </Field>
          </div>
          <div className="mt-3 space-y-3">
            <Field label="Allergies" htmlFor="allergies">
              <Textarea id="allergies" value={profile.allergies || ""}
                        onChange={(event) => setProfile((prev) => ({ ...prev, allergies: event.target.value }))} />
            </Field>
            <Field label="Ongoing conditions" htmlFor="conditions">
              <Textarea id="conditions" value={profile.conditions || ""}
                        onChange={(event) => setProfile((prev) => ({ ...prev, conditions: event.target.value }))} />
            </Field>
          </div>
          <div className="mt-4 flex items-center gap-3">
            <Button onClick={saveProfile}>Save profile</Button>
            {saved && <Badge tone="accent">Saved</Badge>}
          </div>
        </Card>

        <div className="space-y-4">
          <Card className="p-4 sm:p-5">
            <h2 className="text-[13.5px] font-semibold text-ink">Consent</h2>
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
                      onClick={() => toggleConsent(type, !granted)}
                      className={`mt-1 h-5 w-9 shrink-0 rounded-full border transition-colors ${
                        granted ? "border-accent bg-accent" : "border-line bg-canvas"
                      }`}
                      role="switch"
                      aria-checked={granted}
                      aria-label={copy}
                    >
                      <span
                        className={`block h-4 w-4 rounded-full bg-white shadow transition-transform ${
                          granted ? "translate-x-[18px]" : "translate-x-[2px]"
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
            <h2 className="text-[13px] font-medium">Account</h2>
            <p className="mt-1 text-[11.5px] text-muted">{user?.email} · role {user?.role}</p>
            <div className="mt-3 space-y-2">
              <p className="text-[11.5px] leading-relaxed text-muted">
                Deleting your account removes plans, appointments, reports, conversations and expenses.
                Security audit entries are kept with the account reference anonymised.
              </p>
              <Input placeholder='Type "DELETE" to confirm' value={confirmDelete}
                     onChange={(event) => setConfirmDelete(event.target.value)} />
              <div className="flex flex-wrap items-center gap-2">
                <Button variant="danger" size="sm" disabled={confirmDelete !== "DELETE"} onClick={deleteAccount}>
                  Delete my account
                </Button>
                <Button variant="secondary" size="sm" onClick={logout}>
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
