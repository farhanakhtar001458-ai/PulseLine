"use client";

import Link from "next/link";
import { useState } from "react";
import { Brand } from "@/components/Shell";
import { Button, Card, ErrorNote, Field, Input, Notice } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<string | null>(null);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setResult(null);
    if (!email.trim().includes("@")) {
      setError("Please enter a valid email address.");
      return;
    }
    setBusy(true);
    try {
      const response = await api<{ status: string; message: string }>("/auth/forgot-password", {
        method: "POST",
        body: { email: email.trim() },
        auth: false,
      });
      setResult(response.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not submit your request. Please retry.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-canvas">
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex h-[64px] max-w-[960px] items-center justify-between px-5">
          <Brand />
          <Link href="/login" className="text-[13px] font-medium text-accent hover:text-accent-deep focus-ring">
            ← Back to sign in
          </Link>
        </div>
      </header>

      <main className="mx-auto flex max-w-[460px] flex-col justify-center px-5 py-12">
        <Card className="p-6 sm:p-7">
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-accent">Account recovery</p>
          <h1 className="mt-1.5 font-display text-[24px] font-semibold tracking-[-0.025em] text-ink">
            Reset your password
          </h1>
          <p className="mt-2 text-[13px] leading-relaxed text-muted">
            Enter your account email. If you already remember your password, you can update it directly
            under Profile → Security.
          </p>

          <form onSubmit={submit} className="mt-5 space-y-4">
            <Field label="Email address" htmlFor="reset-email">
              <Input
                id="reset-email"
                type="email"
                autoComplete="email"
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </Field>

            <ErrorNote message={error} />
            {result && (
              <Notice tone="info" title="Request recorded">
                {result}
              </Notice>
            )}

            <Button type="submit" disabled={busy} className="w-full" size="lg">
              {busy ? "Submitting…" : "Request password reset"}
            </Button>
          </form>

          <div className="mt-5 border-t border-line pt-4 text-center text-[12.5px] text-muted">
            <Link href="/login" className="font-semibold text-accent hover:text-accent-deep focus-ring">
              Return to sign in
            </Link>
            <span className="mx-2 text-line">·</span>
            <Link href="/estimator" className="hover:text-ink focus-ring">
              Estimate without an account
            </Link>
          </div>
        </Card>
      </main>
    </div>
  );
}
