"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Brand } from "@/components/Shell";
import { Button, ErrorNote, Field, Input, Select } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function RegisterPage() {
  const { register } = useAuth();
  const router = useRouter();
  const [form, setForm] = useState({
    full_name: "",
    email: "",
    phone: "",
    password: "",
    preferred_language: "en",
  });
  const [consentAi, setConsentAi] = useState(false);
  const [consentTerms, setConsentTerms] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function update(key: keyof typeof form, value: string) {
    setForm((prev) => ({ ...prev, [key]: value }));
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await register({
        full_name: form.full_name.trim(),
        email: form.email.trim(),
        phone: form.phone.trim() || undefined,
        password: form.password,
        preferred_language: form.preferred_language,
        consent_ai_processing: consentAi,
      });
      router.replace("/app");
    } catch (err) {
      if (err instanceof ApiError) setError(err.message);
      else setError("Could not create the account. Please check the details and retry.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[0.95fr_1fr]">
      <aside className="hidden flex-col justify-between bg-ink px-12 py-10 text-white lg:flex">
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-white/50">PulseLine</p>
        <div>
          <p className="font-display text-[30px] leading-[1.2]">
            Your health data stays yours.
          </p>
          <ul className="mt-6 space-y-3 text-sm leading-relaxed text-white/70">
            <li>Consent is recorded per purpose and every change is kept.</li>
            <li>Reports are stored privately with short-lived signed download links.</li>
            <li>You can delete your account and its records from the privacy screen.</li>
            <li>AI processing is optional and off until you enable it.</li>
          </ul>
        </div>
        <p className="text-[11px] text-white/40">
          Not a substitute for medical advice, diagnosis or treatment.
        </p>
      </aside>

      <div className="flex flex-col px-6 py-8 md:px-14">
        <Brand />
        <div className="flex flex-1 items-center py-8">
          <div className="w-full max-w-[420px] animate-fade-up">
            <h1 className="font-display text-3xl tracking-[-0.01em] text-ink">Create your account</h1>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Free, and no payment details. You can estimate costs without an account too.
            </p>

            <form onSubmit={submit} className="mt-7 space-y-4">
              <Field label="Full name" htmlFor="name">
                <Input id="name" required value={form.full_name}
                       onChange={(event) => update("full_name", event.target.value)} placeholder="Aarav Sharma" />
              </Field>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Email" htmlFor="email">
                  <Input id="email" type="email" required value={form.email}
                         onChange={(event) => update("email", event.target.value)} placeholder="you@example.com" />
                </Field>
                <Field label="Phone (optional)" htmlFor="phone">
                  <Input id="phone" value={form.phone}
                         onChange={(event) => update("phone", event.target.value)} placeholder="+91…" />
                </Field>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Password" htmlFor="password" hint="At least 8 characters with a letter and a number.">
                  <Input id="password" type="password" required minLength={8} value={form.password}
                         onChange={(event) => update("password", event.target.value)} placeholder="••••••••" />
                </Field>
                <Field label="Preferred language" htmlFor="language">
                  <Select id="language" value={form.preferred_language}
                          onChange={(event) => update("preferred_language", event.target.value)}>
                    <option value="en">English</option>
                    <option value="hi">हिंदी (Hindi)</option>
                    <option value="hinglish">Hinglish</option>
                  </Select>
                </Field>
              </div>

              <label className="flex gap-2.5 rounded-lg border border-line bg-surface p-3 text-[12.5px] leading-relaxed text-muted">
                <input type="checkbox" checked={consentAi} onChange={(event) => setConsentAi(event.target.checked)}
                       className="mt-0.5 h-4 w-4 accent-[#4F46E5]" />
                <span>
                  Allow PulseLine to use AI features (assistant, voice, report summaries). You can withdraw this
                  any time in Privacy settings.
                </span>
              </label>
              <label className="flex gap-2.5 text-[12.5px] leading-relaxed text-muted">
                <input type="checkbox" checked={consentTerms} required
                       onChange={(event) => setConsentTerms(event.target.checked)}
                       className="mt-0.5 h-4 w-4 accent-[#4F46E5]" />
                <span>
                  I understand PulseLine provides navigation and cost information, not medical advice, and I
                  accept the terms of use and privacy notice.
                </span>
              </label>

              <ErrorNote message={error} />
              <Button type="submit" className="w-full" disabled={busy || !consentTerms}>
                {busy ? "Creating account…" : "Create account"}
              </Button>
            </form>

            <p className="mt-6 text-sm text-muted">
              Already registered?{" "}
              <Link href="/login" className="font-medium text-accent underline-offset-2 hover:underline">
                Sign in
              </Link>
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
